r"""Reproduction script: transgear arm (MHA-PD-18; ch. 23; 1 used).

The steel link of the paper-drive hanger: it swings on the MHA-PD-VN-57 shoulder
screw at the pivot P, carries the disc cluster's MHA-PD-23 pin at S, the
MHA-PD-19 plate on two #8-32 taps between them, and the MHA-PD-VN-58 latch pin in
its square end (``pd_transgear_arm_geometry``; the sheet's contract is
``pd_transgear_arm_spec``).

Layout (part frame of ``pd_transgear_arm_geometry``: origin on P at the FRONT
face, +X to the square end, +Z to the rear face):

* ``ArmOutline`` (Front plane): the R12.5 pivot round, the two straight edges
  tangent to it, cut square at the tip station by the 14-wide end face;
  extruded ``THICKNESS`` toward +Z as ``Arm``.
* ``PivotBore``: the Ø4.9 running bore through at P.
* ``PinBore``: the Ø.126 reamed bore through at S the MHA-PD-23 pin is bonded
  in, cut normal to the faces (the pin's head seats on the rear face).
* ``PinBoreRearMouth``: the bore's 45-degree rear mouth, clearing the pin's
  seat root: a revolved cut whose profile ``PinBoreRearMouthProfile`` lies on
  ``PinBoreSectionPlane`` (x = PIN_STATION, section D-D's cutting plane), so
  D-D imports its toleranced leg.
* ``PlateTaps``: native Hole Wizard taps through from the rear face, with
  ``PlateTapRearEntryBreaks`` and ``PlateTapFrontExitBreaks`` at the title
  block's edge break; spotted through MHA-PD-19's screw holes at assembly,
  so they carry no frame and their stations print as references.
* ``SpotFace``: the rear spot face, a revolved cut whose profile (Top plane,
  the arm's centreline section) dimensions its floor from the FRONT face.
* ``PinHole``: the blind latch-pin hole, reamed for the dowel's press,
  sketched on the square end face to its full-diameter depth, printed as a
  MIN; ``PinHolePoint`` revolves its 118-degree drill point on the floor
  (profile ``PinHolePointProfile`` on the Top plane, the hole's axial
  section). The dowel is pressed to its proud height at assembly, short of
  the point.
* ``StationReference`` (blanked): the printed stations of the pin bore and
  the plate taps from P; the Hole Wizard placement sketches that drive the
  taps are not importable.

Datums (all blanked): ``Axis1`` pivot, ``Axis2`` pin, ``Axis3``/``Axis4``
plate taps, ``Axis5`` latch pin; planes ``PinBoreSectionPlane``,
``RearFace`` (z = THICKNESS), ``PivotHeadSeat`` (the spot-face floor, the
pivot head's seat) and ``EndFace`` (x = TIP_STATION).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_arm.py
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable
from typing import Any

import _telemetry
from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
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
from _sketch_circle import define_circle
from _drawing_dimension_insert import (
    add_angular_reference_dimension,
    add_diametric_linear_dimension,
)
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import (
    set_dimension_basic_tolerance,
    set_dimension_symmetric_tolerance,
)
from _document_units import apply_package_model_units
from _hole_spec import DRILL_POINT_H, blind_cut_dia_mm
from _holes import find_planar_face, wizard_holes
from _minimum_limits_tolerance import set_limits_at_minimum
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from _saved_part_guard import require_saved_drawing_properties
from _visibility import blank_reference_geometry
from pd_transgear_arm_geometry import (
    LOCATOR_SITES_MM,
    LOCATOR_HOLE_DIA_MM,
    EDGE_LEAN,
    END_HALF_WIDTH,
    PIN_BORE_DIA,
    PIN_MOUTH_CHAMFER,
    PIN_MOUTH_CHAMFER_LIMITS,
    PIN_HOLE_DEPTH,
    PIN_HOLE_POINT_LENGTH,
    PIN_HOLE_DIA,
    PIN_HOLE_Z,
    PIN_STATION,
    PIVOT_BORE_DIA,
    PIVOT_END_R,
    PIVOT_TANGENT_X,
    PIVOT_TANGENT_Y,
    PLATE_TAP_SPEC,
    PLATE_TAP_STATIONS,
    PLATE_TAP_ENTRY_BREAK_MAX_MM,
    PLATE_TAP_EXIT_BREAK_MAX_MM,
    SPOT_FACE_CORNER_R_MAX,
    SPOT_FACE_DEPTH,
    SPOT_FACE_DIA,
    SPOT_FACE_FLOOR_FROM_FRONT,
    THICKNESS,
    TIP_STATION,
    UNIT,
)
from pd_transgear_arm_spec import (
    BASIC_REDUCER_DIMENSIONS,
    COUNTERBORE_PREFIX,
    GEOMETRIC_CONTROLS,
    MAX_SUFFIX,
    MIN_SUFFIX,
    PART_DATUMS,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ISOMETRIC_VIEW_NOTE,
    SPOT_FACE_FLOOR_TOLERANCE,
)

PART_NAME = "pd-transgear-arm"
MATERIAL = "Plain Carbon Steel"  # AISI 1018; see _appearance.apply_material
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)

THROUGH_CUT_DEPTH = 4.0 * THICKNESS  # mid-plane total; > the arm's thickness
# The spot-face profile runs this far past the rear face so the revolved cut
# clears it (not printed).
SPOT_FACE_OVERRUN = SPOT_FACE_DEPTH
# The rear mouth's profile runs this far past the rear face, and its axis
# this far again, so the revolved cut clears the face (not printed).
PIN_MOUTH_OVERRUN = 1.0
# The flank angle's text in the model sketch: in the wedge over the upper
# edge, between it and the horizontal through its tangent point, short of
# the pin bore (the sheet moves it to its own place).
FLANK_ANGLE_TEXT_XY = (45.0, PIVOT_TANGENT_Y - 1.0)

_R_BORE = PIVOT_BORE_DIA / 2.0
_R_SPOT = SPOT_FACE_DIA / 2.0
_R_PIN = PIN_HOLE_DIA / 2.0
_R_PIN_BORE = PIN_BORE_DIA / 2.0
_R_PLATE = blind_cut_dia_mm(PLATE_TAP_SPEC) / 2.0
# Small ordinary entry/exit breaks retain full thread; neither mouth needs
# the old wide countersink. The rear screw is inserted by its actual thread.


def _outline_area() -> float:
    """The pivot round's sector (π + 2λ) plus the polygon P, lower tangent
    point, lower end corner, upper end corner, upper tangent point."""
    sector = 0.5 * PIVOT_END_R**2 * (math.pi + 2.0 * EDGE_LEAN)
    polygon = (
        (0.0, 0.0),
        (PIVOT_TANGENT_X, -PIVOT_TANGENT_Y),
        (TIP_STATION, -END_HALF_WIDTH),
        (TIP_STATION, END_HALF_WIDTH),
        (PIVOT_TANGENT_X, PIVOT_TANGENT_Y),
    )
    shoelace = sum(
        x0 * y1 - x1 * y0
        for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1], strict=True)
    )
    return sector + 0.5 * shoelace


def _csk_volume(csk: float, r: float) -> float:
    """One 45-degree countersink ring on a drill of radius ``r``."""
    return math.pi * csk**2 * (r + csk / 3.0)


def _floor_corner_volume(radius: float, wall_r: float) -> float:
    """Metal a floor corner arc of ``radius`` leaves inside a pocket wall at
    ``wall_r``: the (1 - pi/4) r^2 spandrel, revolved at its centroid, which
    stands r (10 - 3 pi) / (3 (4 - pi)) in from the wall
    (build_pd_transgear_knob_cup)."""
    centroid_in = radius * (10.0 - 3.0 * math.pi) / (3.0 * (4.0 - math.pi))
    return (1.0 - math.pi / 4.0) * radius**2 * 2.0 * math.pi * (wall_r - centroid_in)


V_ARM = _outline_area() * THICKNESS
V_BORE = math.pi * _R_BORE**2 * THICKNESS
V_PIN_BORE = math.pi * _R_PIN_BORE**2 * THICKNESS
V_PIN_MOUTH = _csk_volume(PIN_MOUTH_CHAMFER, _R_PIN_BORE)
V_PLATE = len(PLATE_TAP_STATIONS) * math.pi * _R_PLATE**2 * THICKNESS
V_PLATE_EDGE_BREAKS = len(PLATE_TAP_STATIONS) * (
    _csk_volume(PLATE_TAP_ENTRY_BREAK_MAX_MM, _R_PLATE)
    + _csk_volume(PLATE_TAP_EXIT_BREAK_MAX_MM, _R_PLATE)
)
V_SPOT = math.pi * (_R_SPOT**2 - _R_BORE**2) * SPOT_FACE_DEPTH - _floor_corner_volume(
    SPOT_FACE_CORNER_R_MAX, _R_SPOT
)
V_PIN = math.pi * _R_PIN**2 * PIN_HOLE_DEPTH
V_PIN_POINT = math.pi * _R_PIN**2 * PIN_HOLE_POINT_LENGTH / 3.0


def _mass(adapter: Any) -> tuple[float, list[float]]:
    res = adapter.get_mass_properties()
    if not res.is_success:
        raise RuntimeError(f"arm mass properties failed: {res.error}")
    return float(res.data.volume), [float(c) for c in res.data.center_of_mass]


def _as_construction(adapter: Any, entity_id: str) -> None:
    """Flag a registered sketch line as construction geometry (the flag is
    ISketchSegment's, not the derived ISketchLine's)."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _open_end_face_sketch(adapter: Any) -> tuple[float, float, bool]:
    """Open a sketch ON the square end face; map the pin-hole centre into it.

    A sketch on a reference plane coincident with the face would display the
    blind depth from the blanked plane; a face sketch anchors it on the real
    end-face edge (the pinion-bracket pin-seat precedent).  The face's sketch
    axes are SolidWorks' choice, so the centre maps through
    ``ModelToSketchTransform``.  Returns the sketch ``(u, v)`` and whether the
    sketch normal points OUT of the end face (+X).
    """
    import pythoncom
    from win32com.client import VARIANT

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    centre = (TIP_STATION, 0.0, PIN_HOLE_Z)
    face = find_planar_face(model, (1.0, 0.0, 0.0), [list(centre)])
    model.ClearSelection2(True)
    if not _early_bound(face, "IEntity").Select2(False, 0):
        raise RuntimeError("latch-pin hole: end face Select2 failed")
    adapter.currentSketchManager = model.SketchManager
    adapter._reset_sketch_entity_registry()
    model.SketchManager.InsertSketch(True)
    active = adapter.currentModel.GetActiveSketch2()
    if active is None:
        raise RuntimeError("latch-pin hole: no active sketch on the end face")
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

    u, v, w = to_sketch(centre)
    if abs(w) > 1e-4:
        raise RuntimeError(f"latch-pin hole centre is {w:g} mm off the end-face sketch")
    w_out = to_sketch((TIP_STATION + 1.0, 0.0, PIN_HOLE_Z))[2]
    if abs(abs(w_out) - 1.0) > 1e-4:
        raise RuntimeError(f"end-face sketch normal is not along X (w {w_out:g})")
    return u, v, w_out > 0.0


@_telemetry.traced("part.pin_section_sketch")
def _pin_section_sketch(
    adapter: Any,
) -> tuple[Callable[[float, float], tuple[float, float]], bool]:
    """Map points of the pin bore's axial plane (x = PIN_STATION), given as
    (model y, model z), into the ACTIVE sketch on ``PinBoreSectionPlane``.

    An offset plane's sketch axes are SolidWorks' choice (the arm plate's
    countersink profiles), so the points go through ``ModelToSketchTransform``;
    only that model Y and Z lie along the sketch axes, and that the sketch
    origin is the pin axis on the front face, is required.  Returns the mapper
    and whether the pin axis (model Z) runs along sketch u.
    """
    import pythoncom
    from win32com.client import VARIANT

    active = adapter.currentModel.GetActiveSketch2()
    if active is None:
        raise RuntimeError("pin bore rear mouth: no active sketch")
    sketch = _early_bound(active, "ISketch")
    math_util = _early_bound(adapter.swApp.GetMathUtility(), "IMathUtility")
    xform = _early_bound(sketch.ModelToSketchTransform, "IMathTransform")

    def raw(y_mm: float, z_mm: float) -> tuple[float, ...]:
        point = math_util.CreatePoint(
            VARIANT(
                pythoncom.VT_ARRAY | pythoncom.VT_R8,
                [PIN_STATION / 1000.0, y_mm / 1000.0, z_mm / 1000.0],
            )
        )
        mapped = _early_bound(
            _early_bound(point, "IMathPoint").MultiplyTransform(xform), "IMathPoint"
        )
        return tuple(c * 1000.0 for c in mapped.ArrayData)

    origin = raw(0.0, 0.0)
    if max(map(abs, origin)) > 1e-6:
        raise RuntimeError(f"pin bore rear mouth: sketch origin maps to {origin!r}")
    along_y = tuple(c - o for c, o in zip(raw(1.0, 0.0), origin, strict=True))
    along_z = tuple(c - o for c, o in zip(raw(0.0, 1.0), origin, strict=True))

    def axis_of(delta: tuple[float, ...]) -> int:
        hits = [i for i in (0, 1) if abs(abs(delta[i]) - 1.0) < 1e-6]
        if len(hits) != 1 or abs(delta[1 - hits[0]]) > 1e-6 or abs(delta[2]) > 1e-6:
            raise RuntimeError(f"pin bore rear mouth: model axis maps to sketch {delta!r}")
        return hits[0]

    axial = axis_of(along_z)
    if axis_of(along_y) == axial:
        raise RuntimeError("pin bore rear mouth: model Y and Z map to one sketch axis")

    @_telemetry.traced("part.pin_section_map")
    def to_sketch(y_mm: float, z_mm: float) -> tuple[float, float]:
        u, v, _w = raw(y_mm, z_mm)
        return (0.0 if abs(u) < 1e-9 else u, 0.0 if abs(v) < 1e-9 else v)

    return to_sketch, axial == 0


@_telemetry.traced("part.transgear_arm.dimension_text", label_param="dimension_name")
def _author_dimension_text(
    adapter: Any,
    feature_name: str,
    dimension_name: str,
    *,
    lane: int,
    text: str,
    limit: float | None = None,
) -> None:
    """Author ``text`` on one lane of ``dimension_name@feature_name``, a
    dimension with no native tolerance (build_pd_transgear_front_bushing's
    " MAX" suffix): a single limit's " MIN" suffix (lane 2,
    swDimensionTextSuffix: swTolMIN prints a lowercase "min."), whose model
    value must be the printed ``limit`` mm, or the counterbore symbol as the
    prefix (lane 1, swDimensionTextPrefix).  The drawing imports the text
    with the dimension.
    """
    label = f"{dimension_name}@{feature_name}"
    display, dimension = _named_dimension(adapter, feature_name, dimension_name)
    if limit is not None and not math.isclose(
        float(dimension.SystemValue), limit / 1000.0, abs_tol=1e-9
    ):
        raise RuntimeError(
            f"{label}: nominal {float(dimension.SystemValue) * 1000.0:.7f} "
            f"is not the limit {limit:g}"
        )
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    if int(tolerance.Type) != 0:  # swTolType_e.swTolNONE
        raise RuntimeError(f"{label}: carries native tolerance type {int(tolerance.Type)}")
    display = _early_bound(display, "IDisplayDimension")
    display.SetText(lane, text)
    if str(display.GetText(lane) or "") != text:
        raise RuntimeError(f"{label}: text lane {lane} did not persist {text!r}")
    _telemetry.success(f"{label}: lane {lane} {text!r}")


def build(adapter: Any) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations).  The mm suffix is load-bearing: this
    # is an INCH document and the equation manager reads bare numbers in
    # document units.
    for name, value in (
        ("ArmThickness", THICKNESS),
        ("PivotEndR", PIVOT_END_R),
        ("TipStation", TIP_STATION),
        ("EndWidth", 2.0 * END_HALF_WIDTH),
        ("PivotBoreDia", PIVOT_BORE_DIA),
        ("PinBoreDia", PIN_BORE_DIA),
        ("PinMouthChamfer", PIN_MOUTH_CHAMFER),
        ("SpotFaceDia", SPOT_FACE_DIA),
        ("SpotFaceFloor", SPOT_FACE_FLOOR_FROM_FRONT),
        ("SpotCornerR", SPOT_FACE_CORNER_R_MAX),
        ("PinStation", PIN_STATION),
        ("PlateTapStation1", PLATE_TAP_STATIONS[0]),
        ("PlateTapStation2", PLATE_TAP_STATIONS[1]),
        ("PinHoleDia", PIN_HOLE_DIA),
        ("PinHoleDepth", PIN_HOLE_DEPTH),
        ("PinHoleZ", PIN_HOLE_Z),
        ("LocatorX", LOCATOR_SITES_MM[0][0]),
        ("LocatorY1", abs(LOCATOR_SITES_MM[0][1])),
        ("LocatorY2", abs(LOCATOR_SITES_MM[1][1])),
        ("LocatorDia", LOCATOR_HOLE_DIA_MM),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # --- Outline: R12.5 about P, tangent edges, square 14-wide end ----------
    # Equal tangent lengths from the two end corners put them symmetric about
    # the centreline; the end width, the tip station and the pivot radius
    # then fix the lean the geometry module derives from the r7 round.
    outline = SketchDims()
    check("create_sketch arm outline", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    tx, ty = PIVOT_TANGENT_X, PIVOT_TANGENT_Y
    upper = check(
        "upper edge", adapter.add_line(TIP_STATION, END_HALF_WIDTH, tx, ty)
    )
    pivot_round = check("pivot round", adapter.add_arc(0.0, 0.0, tx, ty, tx, -ty))
    lower = check(
        "lower edge", adapter.add_line(tx, -ty, TIP_STATION, -END_HALF_WIDTH)
    )
    end_face = check(
        "square end",
        adapter.add_line(
            TIP_STATION, -END_HALF_WIDTH, TIP_STATION, END_HALF_WIDTH
        ),
    )
    set_sketch_direct_db(adapter, False)
    anchor_point_to_origin(
        adapter, f"{pivot_round}.center", 0.0, 0.0, "pivot round centre"
    )
    for label, e1, e2, relation in (
        ("upper edge tangent", upper, pivot_round, "tangent"),
        ("lower edge tangent", pivot_round, lower, "tangent"),
        ("edges symmetric", upper, lower, "equal"),
    ):
        check(label, adapter.add_sketch_constraint(e1, e2, relation))
    check(
        "square end vertical",
        adapter.add_sketch_constraint(end_face, None, "vertical"),
    )
    check(
        "pivot radius",
        adapter.add_sketch_dimension(pivot_round, None, "radial", PIVOT_END_R),
    )
    outline.record("PivotEndR", '"PivotEndR"')
    dimension_between(
        adapter,
        f"{pivot_round}.center",
        f"{end_face}.start",
        "horizontal_distance",
        TIP_STATION,
        "tip station",
    )
    outline.record("TipStation", '"TipStation"')
    check(
        "end width",
        adapter.add_sketch_dimension(
            end_face, None, "linear", 2.0 * END_HALF_WIDTH
        ),
    )
    outline.record("EndWidth", '"EndWidth"')
    # The flank's lean to the P-T centreline, a driven reference the sheet
    # prints for the vise set-up (owner ruling 2026-11-20 (Pedro), #2424
    # option B: "B, C and D together in the #2019 stock-change").  It is
    # taken from a short horizontal (parallel to P-T) at the upper edge's
    # tangent point, so its vertex is on the part and its wedge stands
    # outside the outline (machinist review r1: from the centreline the
    # vertex fell 160 mm past the square end and the text inside the arm).
    # The line ends over P, so the outline gains no driving constraint.
    set_sketch_direct_db(adapter, True)
    flank_reference = check(
        "flank reference", adapter.add_centerline(tx, ty, 0.0, ty)
    )
    set_sketch_direct_db(adapter, False)
    for label, e1, e2, relation in (
        ("flank reference on the tangent point", f"{flank_reference}.start", f"{upper}.end", "coincident"),
        ("flank reference ends over P", f"{flank_reference}.end", f"{pivot_round}.center", "vertical_points"),
    ):
        check(label, adapter.add_sketch_constraint(e1, e2, relation))
    check(
        "flank reference horizontal",
        adapter.add_sketch_constraint(flank_reference, None, "horizontal"),
    )
    add_angular_reference_dimension(
        adapter,
        flank_reference,
        upper,
        FLANK_ANGLE_TEXT_XY,
        "flank angle to the P-T centreline",
        expected_degrees=math.degrees(EDGE_LEAN),
    )
    outline.record("FlankAngle")
    ensure_fully_defined(adapter, "arm outline")
    check("exit_sketch arm outline", adapter.exit_sketch())
    name_last_feature(adapter, "ArmOutline")
    drive_jobs += outline.apply(adapter, "ArmOutline")
    check(
        "extrude arm",
        adapter.create_extrusion(ExtrusionParameters(depth=THICKNESS)),
    )
    name_last_feature(adapter, "Arm")
    drive_jobs += [(name_dimensions(adapter, "Arm", ["Depth"])[0], '"ArmThickness"')]
    expected = V_ARM
    volume_check(adapter, "arm blank", expected, 0.002 * expected)
    _, com = _mass(adapter)
    if abs(com[2] - THICKNESS / 2.0) > 0.01:
        raise RuntimeError(
            f"arm blank centre of mass z = {com[2]:.3f}, expected "
            f"{THICKNESS / 2.0:.3f}: the extrusion must run toward +Z"
        )

    # --- Pivot bore through at P ---------------------------------------------
    bore = SketchDims()
    check("create_sketch pivot bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        _R_BORE,
        "pivot bore",
        dims=bore,
        names=(None, None, "PivotBoreDia"),
        drives=(None, None, '"PivotBoreDia"'),
    )
    ensure_fully_defined(adapter, "pivot bore sketch")
    check("exit_sketch pivot bore", adapter.exit_sketch())
    name_last_feature(adapter, "PivotBoreProfile")
    drive_jobs += bore.apply(adapter, "PivotBoreProfile")
    check(
        "cut pivot bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=THROUGH_CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "PivotBore")
    expected -= V_BORE
    volume_check(adapter, "arm with pivot bore", expected, 0.01 * V_BORE)

    # --- Pin bore through at S: the MHA-PD-23 press, reamed square to the faces
    pin_bore = SketchDims()
    check("create_sketch pin bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        PIN_STATION,
        0.0,
        _R_PIN_BORE,
        "pin bore",
        dims=pin_bore,
        names=("PinBoreX", None, "PinBoreDia"),
        drives=('"PinStation"', None, '"PinBoreDia"'),
    )
    ensure_fully_defined(adapter, "pin bore sketch")
    check("exit_sketch pin bore", adapter.exit_sketch())
    name_last_feature(adapter, "PinBoreProfile")
    drive_jobs += pin_bore.apply(adapter, "PinBoreProfile")
    check(
        "cut pin bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=THROUGH_CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "PinBore")
    expected -= V_PIN_BORE
    volume_check(adapter, "arm with pin bore", expected, 0.01 * V_PIN_BORE)

    # --- Pin bore rear mouth: a 45-degree revolved cut about the pin axis.
    # Its profile lies on section D-D's cutting plane, so D-D imports the
    # toleranced leg (#2174): a sketch on a dedicated plane in a cut-face-only
    # section's cut, as sm_gooseneck's counterbore. A chamfer feature's leg
    # reached no view of D-D, picked on +X or on +Y (runs 20261103T155747207Z
    # and 20261103T174329095Z).  The profile spans the bore's empty middle
    # from its floor on the axis, the leg's depth below the rear face, out
    # past the face; only the mouth's ring is metal.
    check(
        "create_plane PinBoreSectionPlane",
        adapter.create_plane(
            CreatePlaneParameters(mode="offset", base_plane="Right Plane", offset=PIN_STATION)
        ),
    )
    name_last_feature(adapter, "PinBoreSectionPlane")
    drive_jobs.append(
        (
            name_dimensions(adapter, "PinBoreSectionPlane", ["PinBoreSectionPlaneOffset"])[0],
            '"PinStation"',
        )
    )
    mouth = SketchDims()
    check(
        "create_sketch pin bore rear mouth",
        adapter.create_sketch("PinBoreSectionPlane"),
    )
    to_sketch, axial_on_u = _pin_section_sketch(adapter)
    # The pin axis (model Z) reads along "axial", the bore's radius (model Y)
    # along "radial".
    axial, radial = ("horizontal", "vertical") if axial_on_u else ("vertical", "horizontal")
    beyond = THICKNESS + PIN_MOUTH_OVERRUN
    floor_z = THICKNESS - PIN_MOUTH_CHAMFER
    rim_r = _R_PIN_BORE + PIN_MOUTH_CHAMFER
    profile = [
        to_sketch(0.0, floor_z),
        to_sketch(_R_PIN_BORE, floor_z),
        to_sketch(rim_r, THICKNESS),
        to_sketch(rim_r, beyond),
        to_sketch(0.0, beyond),
    ]
    set_sketch_direct_db(adapter, True)
    mouth_axis = check(
        "pin bore rear mouth axis",
        adapter.add_centerline(
            *profile[4], *to_sketch(0.0, beyond + PIN_MOUTH_OVERRUN)
        ),
    )
    floor, mouth_leg, rim, top, axis_side = add_line_chain(adapter, profile)
    set_sketch_direct_db(adapter, False)
    for line, relation in (
        (floor, radial),
        (rim, axial),
        (top, radial),
        (axis_side, axial),
        (mouth_axis, axial),
    ):
        check(
            f"pin bore rear mouth {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    check(
        "pin bore rear mouth axis on the profile",
        adapter.add_sketch_constraint(
            f"{mouth_axis}.start", f"{axis_side}.start", "coincident"
        ),
    )
    check(
        "pin bore rear mouth on the pin axis",
        adapter.add_sketch_constraint(
            f"{axis_side}.start", "origin", f"{axial}_points"
        ),
    )
    check(
        "pin bore rear mouth axis length",
        adapter.add_sketch_dimension(mouth_axis, None, "linear", PIN_MOUTH_OVERRUN),
    )
    mouth.record("PinMouthAxisLength")
    dimension_between(
        adapter, "origin", f"{rim}.start", f"{axial}_distance", THICKNESS,
        "pin bore rear mouth on the rear face",
    )
    mouth.record("PinMouthSeat", '"ArmThickness"')
    dimension_between(
        adapter, f"{rim}.start", f"{rim}.end", f"{axial}_distance", PIN_MOUTH_OVERRUN,
        "pin bore rear mouth overrun",
    )
    mouth.record("PinMouthOverrun")
    check(
        "pin bore rear mouth bore radius",
        adapter.add_sketch_dimension(floor, None, "linear", _R_PIN_BORE),
    )
    mouth.record("PinMouthBoreR", '"PinBoreDia" / 2')
    # The printed leg, across the rear face (D-D shows it on the cut); the
    # equal leg along the bore holds the 45 degrees.
    dimension_between(
        adapter, f"{mouth_leg}.start", f"{mouth_leg}.end", f"{radial}_distance",
        PIN_MOUTH_CHAMFER, "pin bore rear mouth leg on the rear face",
    )
    mouth.record("PinMouthChamfer", '"PinMouthChamfer"')
    dimension_between(
        adapter, f"{mouth_leg}.start", f"{mouth_leg}.end", f"{axial}_distance",
        PIN_MOUTH_CHAMFER, "pin bore rear mouth leg along the bore",
    )
    mouth.record("PinMouthChamferDepth", '"PinMouthChamfer"')
    ensure_fully_defined(adapter, "pin bore rear mouth profile")
    check("exit_sketch pin bore rear mouth", adapter.exit_sketch())
    name_last_feature(adapter, "PinBoreRearMouthProfile")
    drive_jobs += mouth.apply(adapter, "PinBoreRearMouthProfile")
    check(
        "revolve-cut pin bore rear mouth",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "PinBoreRearMouth")
    expected -= V_PIN_MOUTH
    volume_check(
        adapter, "pin bore rear mouth", expected, 0.03 * V_PIN_MOUTH + 0.05
    )

    # --- Plate taps through, with ordinary rear entry/front exit breaks ----
    plate = wizard_holes(
        adapter,
        PLATE_TAP_SPEC,
        [[x, 0.0, THICKNESS] for x in PLATE_TAP_STATIONS],
        (0.0, 0.0, 1.0),
        f"plate taps ({PLATE_TAP_SPEC.size} through)",
        name="PlateTaps",
        expect_dia_mm=2.0 * _R_PLATE,
        placement_dims=[
            (("PlateTapX1", '"PlateTapStation1"'), (None, None)),
            (("PlateTapX2", '"PlateTapStation2"'), (None, None)),
        ],
    )
    drive_jobs += plate.placement_drive_jobs
    expected -= V_PLATE
    volume_check(adapter, "arm with plate taps", expected, 0.03 * V_PLATE)
    for label, leg, z_face, feature in (
        ("rear plate-tap entry breaks", PLATE_TAP_ENTRY_BREAK_MAX_MM, THICKNESS, "PlateTapRearEntryBreaks"),
        ("front plate-tap exit breaks", PLATE_TAP_EXIT_BREAK_MAX_MM, 0.0, "PlateTapFrontExitBreaks"),
    ):
        check(
            label,
            adapter.add_chamfer(
                leg, [[x + _R_PLATE, 0.0, z_face] for x in PLATE_TAP_STATIONS],
            ),
        )
        name_last_feature(adapter, feature)
    expected -= V_PLATE_EDGE_BREAKS
    volume_check(
        adapter, "plate-tap edge breaks", expected, 0.03 * V_PLATE_EDGE_BREAKS + 0.05
    )

    # --- Rear spot face: revolved in the centreline section so its floor is
    # dimensioned from the FRONT face (the pivot end play, contract §13).
    # Top-plane sketch v is model -Z.  The floor's corner is a tangent arc
    # at its largest acceptable radius, R.020 MAX (the spring's rim seats
    # on the floor; build_pd_transgear_knob_cup's floor corners).
    spot = SketchDims()
    check("create_sketch spot face", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    spot_axis = check(
        "spot face axis",
        adapter.add_centerline(0.0, 0.0, 0.0, -SPOT_FACE_FLOOR_FROM_FRONT),
    )
    top = -(THICKNESS + SPOT_FACE_OVERRUN)
    rc = SPOT_FACE_CORNER_R_MAX
    floor_end = (_R_SPOT - rc, -SPOT_FACE_FLOOR_FROM_FRONT)
    wall_start = (_R_SPOT, -SPOT_FACE_FLOOR_FROM_FRONT - rc)
    (spot_floor,) = add_line_chain(
        adapter, [(0.0, -SPOT_FACE_FLOOR_FROM_FRONT), floor_end], close=False
    )
    # add_arc is CCW: wall (0 deg) -> floor (90 deg) is the quarter arc.
    spot_corner = check(
        "spot face floor corner",
        adapter.add_arc(_R_SPOT - rc, wall_start[1], *wall_start, *floor_end),
    )
    spot_wall, spot_top, spot_axis_side = add_line_chain(
        adapter,
        [wall_start, (_R_SPOT, top), (0.0, top), (0.0, -SPOT_FACE_FLOOR_FROM_FRONT)],
        close=False,
    )
    set_sketch_direct_db(adapter, False)
    for line, relation in (
        (spot_floor, "horizontal"),
        (spot_wall, "vertical"),
        (spot_top, "horizontal"),
        (spot_axis_side, "vertical"),
    ):
        check(
            f"spot face profile {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    for first, second, label in (
        (spot_floor, spot_corner, "floor"),
        (spot_corner, spot_wall, "wall"),
    ):
        check(
            f"spot face corner tangent to the {label}",
            adapter.add_sketch_constraint(first, second, "tangent"),
        )
    check(
        "spot face axis vertical",
        adapter.add_sketch_constraint(spot_axis, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter, f"{spot_axis}.start", 0.0, 0.0, "spot face axis on P"
    )
    add_diametric_linear_dimension(
        adapter, spot_axis, spot_wall, (_R_SPOT, top - 4.0), "SpotFaceDia"
    )
    spot.record("SpotFaceDia", '"SpotFaceDia"')
    dimension_between(
        adapter,
        f"{spot_axis}.start",
        f"{spot_floor}.end",
        "vertical_distance",
        SPOT_FACE_FLOOR_FROM_FRONT,
        "spot-face floor from the front face",
    )
    spot.record("FloorDepth", '"SpotFaceFloor"')
    check(
        "spot face floor corner radius",
        adapter.add_sketch_dimension(spot_corner, None, "radial", rc),
    )
    spot.record("SpotCornerR", '"SpotCornerR"')
    # The profile's height past the floor only has to clear the rear face;
    # it is not printed.
    check(
        "spot face profile height",
        adapter.add_sketch_dimension(
            spot_wall,
            None,
            "linear",
            THICKNESS + SPOT_FACE_OVERRUN - SPOT_FACE_FLOOR_FROM_FRONT - rc,
        ),
    )
    spot.record("SpotFaceHeight")
    ensure_fully_defined(adapter, "spot face profile")
    check("exit_sketch spot face", adapter.exit_sketch())
    name_last_feature(adapter, "SpotFaceProfile")
    drive_jobs += spot.apply(adapter, "SpotFaceProfile")
    check(
        "revolve-cut spot face",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "SpotFace")
    expected -= V_SPOT
    volume_check(adapter, "arm with rear spot face", expected, 0.02 * V_SPOT)

    # --- Latch-pin hole: blind along -X from the square end face -------------
    # A cut-extrude to the full-diameter depth (the printed MIN), then the
    # drill point revolved on its floor below: the dowel is pressed to its
    # proud height at assembly, short of the point (#3124).
    before, com_before = _mass(adapter)
    pin = SketchDims()
    u, v, normal_out = _open_end_face_sketch(adapter)
    # The face's sketch axes carry model z on one axis and y (= 0) on the
    # other; the one nonzero centre offset is the pin height from the front.
    if abs(abs(u) - PIN_HOLE_Z) < 1e-4 and abs(v) < 1e-4:
        v = 0.0
    elif abs(abs(v) - PIN_HOLE_Z) < 1e-4 and abs(u) < 1e-4:
        u = 0.0
    else:
        raise RuntimeError(
            f"pin-hole centre mapped to unexpected sketch ({u:g}, {v:g})"
        )
    define_circle(
        adapter,
        u,
        v,
        _R_PIN,
        "latch-pin hole",
        dims=pin,
        names=("PinHoleZ", "PinHoleZ", "PinHoleDia"),
        drives=('"PinHoleZ"', '"PinHoleZ"', '"PinHoleDia"'),
    )
    ensure_fully_defined(adapter, "latch-pin hole sketch")
    check("exit_sketch latch-pin hole", adapter.exit_sketch())
    name_last_feature(adapter, "PinHoleProfile")
    drive_jobs += pin.apply(adapter, "PinHoleProfile")
    # A cut runs opposite the sketch normal unless reversed.
    check(
        "cut latch-pin hole",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=PIN_HOLE_DEPTH, reverse_direction=not normal_out)
        ),
    )
    name_last_feature(adapter, "PinHole")
    drive_jobs += [
        (name_dimensions(adapter, "PinHole", ["PinHoleDepth"])[0], '"PinHoleDepth"')
    ]
    expected -= V_PIN
    after, com_after = _mass(adapter)
    if abs((before - after) - V_PIN) > 0.02 * V_PIN:
        raise RuntimeError(
            f"latch-pin hole removed {before - after:.2f} mm^3, expected "
            f"{V_PIN:.2f}: circle misplaced or cut the wrong way"
        )
    # Material removed at the +X end moves the centre of mass toward -X.
    if com_after[0] >= com_before[0]:
        raise RuntimeError(
            f"latch-pin hole missed the square end (COM x {com_before[0]:.4f} -> "
            f"{com_after[0]:.4f})"
        )
    _telemetry.success(
        f"latch-pin hole (end-face sketch {u:+g}, {v:+g}) removed "
        f"{before - after:.2f} mm^3 (analytic {V_PIN:.2f})"
    )

    # --- Latch-pin hole's drill point: a 118-degree cone on the floor --------
    # Revolved about the hole's axis from its axial section on the Top plane
    # (y = 0; sketch u, v = model X, -Z, as the spot face's profile), so the
    # section A-A that cuts the arm on that plane shows it.  The triangle
    # runs from the floor's centre out to its rim, then in to the tip on the
    # axis; its radial leg is the hole's and its axial leg the point's.
    before, com_before = _mass(adapter)
    point = SketchDims()
    check("create_sketch latch-pin drill point", adapter.create_sketch("Top"))
    floor_x = TIP_STATION - PIN_HOLE_DEPTH
    point_profile = [
        (floor_x, -PIN_HOLE_Z),
        (floor_x, -PIN_HOLE_Z + _R_PIN),
        (floor_x - PIN_HOLE_POINT_LENGTH, -PIN_HOLE_Z),
    ]
    set_sketch_direct_db(adapter, True)
    point_axis = check(
        "latch-pin drill point axis",
        adapter.add_centerline(floor_x, -PIN_HOLE_Z, floor_x + 1.0, -PIN_HOLE_Z),
    )
    point_floor, _point_flank, point_axis_side = add_line_chain(adapter, point_profile)
    set_sketch_direct_db(adapter, False)
    for line, relation in (
        (point_floor, "vertical"),
        (point_axis_side, "horizontal"),
        (point_axis, "horizontal"),
    ):
        check(
            f"latch-pin drill point {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    check(
        "latch-pin drill point axis on the floor centre",
        adapter.add_sketch_constraint(
            f"{point_axis}.start", f"{point_floor}.start", "coincident"
        ),
    )
    check(
        "latch-pin drill point axis length",
        adapter.add_sketch_dimension(point_axis, None, "linear", 1.0),
    )
    point.record("PinHolePointAxisLength")
    dimension_between(
        adapter, "origin", f"{point_floor}.start", "horizontal_distance", floor_x,
        "latch-pin drill point floor station",
    )
    point.record("PinHolePointFloorX", '"TipStation" - "PinHoleDepth"')
    dimension_between(
        adapter, "origin", f"{point_floor}.start", "vertical_distance", PIN_HOLE_Z,
        "latch-pin drill point on the hole axis",
    )
    point.record("PinHolePointZ", '"PinHoleZ"')
    check(
        "latch-pin drill point radius",
        adapter.add_sketch_dimension(point_floor, None, "linear", _R_PIN),
    )
    point.record("PinHolePointR", '"PinHoleDia" / 2')
    check(
        "latch-pin drill point length",
        adapter.add_sketch_dimension(
            point_axis_side, None, "linear", PIN_HOLE_POINT_LENGTH
        ),
    )
    point.record("PinHolePointLength", f'"PinHoleDia" / 2 * {DRILL_POINT_H}')
    ensure_fully_defined(adapter, "latch-pin drill point profile")
    check("exit_sketch latch-pin drill point", adapter.exit_sketch())
    name_last_feature(adapter, "PinHolePointProfile")
    drive_jobs += point.apply(adapter, "PinHolePointProfile")
    check(
        "revolve-cut latch-pin drill point",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "PinHolePoint")
    expected -= V_PIN_POINT
    after, com_after = _mass(adapter)
    if abs((before - after) - V_PIN_POINT) > 0.03 * V_PIN_POINT:
        raise RuntimeError(
            f"latch-pin drill point removed {before - after:.3f} mm^3, expected "
            f"{V_PIN_POINT:.3f}: profile misplaced"
        )
    if com_after[0] >= com_before[0]:
        raise RuntimeError(
            f"latch-pin drill point missed the hole's floor (COM x "
            f"{com_before[0]:.5f} -> {com_after[0]:.5f})"
        )
    _telemetry.success(
        f"latch-pin drill point removed {before - after:.3f} mm^3 "
        f"(analytic {V_PIN_POINT:.3f})"
    )

    # --- REFERENCE sketch: the printed hole stations from P ------------------
    stations = SketchDims()
    check("create_sketch station reference", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    references = (
        ("PinStation", PIN_STATION),
        ("PlateTapStation1", PLATE_TAP_STATIONS[0]),
        ("PlateTapStation2", PLATE_TAP_STATIONS[1]),
    )
    reference_lines = [
        check(f"{name} reference line", adapter.add_line(0.0, 0.0, x, 0.0))
        for name, x in references
    ]
    set_sketch_direct_db(adapter, False)
    for line, (name, _) in zip(reference_lines, references, strict=True):
        _as_construction(adapter, line)
        check(
            f"{name} reference horizontal",
            adapter.add_sketch_constraint(line, None, "horizontal"),
        )
        check(
            f"{name} reference starts on P",
            adapter.add_sketch_constraint(
                f"{line}.start", "origin", "coincident"
            ),
        )
    # Dimensions in creation order; SketchDims renames them by that order.
    for line, (name, x) in zip(reference_lines, references, strict=True):
        dimension_between(
            adapter,
            f"{line}.start",
            f"{line}.end",
            "horizontal_distance",
            x,
            f"{name} reference",
        )
        stations.record(name, f'"{name}"')
    ensure_fully_defined(adapter, "station reference sketch")
    check("exit_sketch station reference", adapter.exit_sketch())
    name_last_feature(adapter, "StationReference")
    drive_jobs += stations.apply(adapter, "StationReference")

    # --- Named datums for the assembly mates ---------------------------------
    for label, plane_b, offset_b, drive_b, want in (
        ("pivot axis", "Right Plane", 0.0, None, "Axis1"),
        ("pin axis", "Right Plane", PIN_STATION, '"PinStation"', "Axis2"),
        (
            "plate tap 1 axis",
            "Right Plane",
            PLATE_TAP_STATIONS[0],
            '"PlateTapStation1"',
            "Axis3",
        ),
        (
            "plate tap 2 axis",
            "Right Plane",
            PLATE_TAP_STATIONS[1],
            '"PlateTapStation2"',
            "Axis4",
        ),
        ("latch-pin axis", "Front Plane", PIN_HOLE_Z, '"PinHoleZ"', "Axis5"),
    ):
        axis = name_bore_axis(
            adapter,
            "Top Plane",
            0.0,
            plane_b,
            offset_b,
            label,
            drive_b=drive_b,
            drive_jobs=drive_jobs,
        )
        if axis != want:
            raise RuntimeError(f"{label} came back {axis!r}, not {want}")
    for plane, base, offset, drive in (
        ("RearFace", "Front Plane", THICKNESS, '"ArmThickness"'),
        ("PivotHeadSeat", "Front Plane", SPOT_FACE_FLOOR_FROM_FRONT, '"SpotFaceFloor"'),
        ("EndFace", "Right Plane", TIP_STATION, '"TipStation"'),
        ("LocatorClock", "Right Plane", LOCATOR_SITES_MM[0][0], '"LocatorX"'),
    ):
        check(
            f"create_plane {plane}",
            adapter.create_plane(
                CreatePlaneParameters(mode="offset", base_plane=base, offset=offset)
            ),
        )
        name_last_feature(adapter, plane)
        drive_jobs.append(
            (name_dimensions(adapter, plane, [f"{plane}Offset"])[0], drive)
        )
    blank_reference_geometry(
        adapter,
        (
            ("PinBoreSectionPlane", "PLANE"),
            ("RearFace", "PLANE"), ("PivotHeadSeat", "PLANE"),
            ("EndFace", "PLANE"), ("LocatorClock", "PLANE"),
        ),
    )

    # Matched through press holes from the actual rear mounting face: the
    # dowel presses in from the rear and punches out from the front.
    locators = SketchDims()
    check("create_sketch locating holes", adapter.create_sketch("RearFace"))
    for index, (x, y) in enumerate(LOCATOR_SITES_MM, 1):
        define_circle(
            adapter, x, y, LOCATOR_HOLE_DIA_MM / 2.0, f"locator {index}",
            dims=locators,
            names=(f"LocatorX{index}", f"LocatorY{index}", f"LocatorDia{index}"),
            drives=('"LocatorX"', f'"LocatorY{index}"', '"LocatorDia"'),
        )
    ensure_fully_defined(adapter, "matched locating hole sketch")
    check("exit_sketch locating holes", adapter.exit_sketch())
    name_last_feature(adapter, "LocatorProfile")
    drive_jobs += locators.apply(adapter, "LocatorProfile")
    before = volume_check(
        adapter, "arm before the locating holes", expected, 0.001 * expected
    )
    check(
        "cut through locating holes",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=THROUGH_CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "LocatorHoles")
    # Judged on the cut's own volume: blind 4.80 sockets would remove 19.6
    # mm^3 less than the through holes, far outside this 2% band, so the
    # check proves the punch-out path reaches the front face.
    v_locators = len(LOCATOR_SITES_MM) * math.pi * (LOCATOR_HOLE_DIA_MM / 2.0)**2 * THICKNESS
    volume_check(
        adapter, "matched through locating holes", before - v_locators, 0.02 * v_locators
    )
    expected -= v_locators
    for index, (x, y) in enumerate(LOCATOR_SITES_MM, 1):
        axis = name_bore_axis(
            adapter, "Top Plane", y, "Right Plane", x, f"locator {index}",
            drive_a=f'"LocatorY{index}"', drive_b='"LocatorX"', drive_jobs=drive_jobs,
        )
        if axis != f"Axis{index + 5}":
            raise RuntimeError(f"locator {index} native axis is {axis!r}")

    # Deferred drive equations; each evaluates to the value just built.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven arm (equations neutral)", expected, 0.001 * expected
    )

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    # Explicit bands (contract §3.1 / §12); every other printed dimension is
    # governed by its places (the spec's DRAWING_PRECISION).  The counterbore's
    # Ø is one of those, at the title block's .XX, under its symbol.
    _author_dimension_text(
        adapter, "SpotFaceProfile", "SpotFaceDia", lane=1, text=COUNTERBORE_PREFIX,
    )
    set_dimension_symmetric_tolerance(
        adapter, "SpotFaceProfile", "FloorDepth", SPOT_FACE_FLOOR_TOLERANCE,
        display_unit=UNIT,
    )
    # The floor corner's one limit: the model value with a " MAX" suffix.
    _author_dimension_text(
        adapter, "SpotFaceProfile", "SpotCornerR", lane=2, text=MAX_SUFFIX,
        limit=SPOT_FACE_CORNER_R_MAX,
    )
    # The locating reams and the latch-pin ream print their set reamer's
    # size and no band (fit audit 2026-11-23): each is accepted with its
    # dowel (pd_transgear_arm_notes, notes 2 and 3).
    for feature_name, dimension_name in BASIC_REDUCER_DIMENSIONS:
        set_dimension_basic_tolerance(adapter, feature_name, dimension_name)
    # PinHoleZ carries no explicit band: its .XXX title-block row governs
    # (coordinator ruling (a), #2019).
    # The full-diameter depth is a MIN over the drill point (#3124 item 3):
    # the model value is the printed limit, " MIN" its suffix.
    _author_dimension_text(
        adapter, "PinHole", "PinHoleDepth", lane=2, text=MIN_SUFFIX,
        limit=PIN_HOLE_DEPTH,
    )
    # The pivot bore carries no band of its own: its DRILL THRU callout takes
    # the title block's DRILLED HOLES row (geometry PIVOT_BORE_DIA_BAND).
    # The pin bore prints the reamer's size with no band (fit audit
    # 2026-11-23): MHA-PD-23 is bonded in it, and its callout carries the
    # fit.
    # The rear mouth's leg, cut at the minimum that clears the MHA-PD-23 seat
    # fillet (pd_transgear_pin_spec), prints its two limits .006-.010, the
    # maximum the title block's break (ruling Q10, auto-selected after
    # timeout 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144).
    set_limits_at_minimum(
        adapter, "PinBoreRearMouthProfile", "PinMouthChamfer",
        limits=PIN_MOUTH_CHAMFER_LIMITS,
        places=DRAWING_PRECISION["PinBoreRearMouthProfile"]["PinMouthChamfer"],
        display_unit=UNIT,
    )
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(adapter, datums=PART_DATUMS, controls=GEOMETRIC_CONTROLS)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_properties(
        adapter, PART_NAME, {
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        }
    )
    # The reference sketch owns printed dimensions but no geometry: hidden in
    # the part; the drawing shows it per view (_drawing_hidden_sketches).
    blank_sketch(adapter, "StationReference")
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

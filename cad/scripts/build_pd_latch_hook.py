r"""Build MHA-PD-14 latch hook (book ch. 23 pp. 58-63; video 4/4).

Formed .032 in half-hard C26000 brass latch that disengages the gearing from
the platen (ch. 23, p. 58). Base mounts on MHA-PD-07 support bar with two
#4-40 screws (MHA-PD-VN-59); a 90 deg ear rises at +X and an arm hangs below,
rolled square to the MHA-PD-VN-58 latch pin with a pin hole and finger tab
(``pd_latch_hook_geometry``, ``pd_latch_hook_spec``).

Part frame: machine axes, origin at ear outer face (x = 0), base underside
(z = 0), and base low-Y edge (y = 0); assembly translates by
``PART_ORIGIN_MACHINE``.

* ``BaseEarProfile`` / ``BaseEar``: Top-plane L section (sketch y = -Z)
  extruded +Y by width, with concentric ``InsideBend`` / ``OutsideBend`` radii.
* ``ArmProfile`` / ``Arm``: Front-plane outline (ear-high top, vertical, roll,
  pin-split straight, tab, radial end) extruded over the arm z band from a
  start offset.
* ``TaperProfile`` / ``Taper``: front-edge taper cut through on Right plane
  (sketch x = -Z).
* ``RootRelief``: inside fillet where the arm front edge meets the ear.
* ``RoundProfile`` / ``Round``: full round at tip along X.
* ``ScrewHoleProfile`` / ``ScrewHoles``: two mounting holes drilled after
  bending, located from the ear outer face.
* ``PinHolePlane`` / ``PinHoleProfile`` / ``PinHole``: revolved pin hole cut
  along U at pin height.
* ``FlatBlank``: blanked Right-plane flat-pattern reference sketch beside the
  part for the drawing.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_latch_hook.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

from _appearance import apply_material
from _check import check
from _com import _early_bound, _read_member
from _document_units import apply_package_model_units
from _dimensions import drive_dimension, name_dimensions, set_global
from _extrude import extrude_at_offset
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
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
from _sketch_chains import define_rectilinear_chain
from _sketch_circle import define_circle
from _drawing_dimension_insert import (
    add_angular_reference_dimension,
    add_diametric_linear_dimension,
)
from _drawing_precision import apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import set_dimension_symmetric_tolerance
from _visibility import blank_reference_geometry
from pd_latch_hook_geometry import (
    ARM_N,
    ARM_U,
    ARM_Z0,
    ARM_Z1,
    BASE_LENGTH,
    BBOX_X,
    BBOX_Y,
    BBOX_Z,
    DEV_ROLL_C,
    DEV_TAB_C,
    DEV_TAPER,
    DEV_TIP,
    EAR_HEIGHT,
    FLAT_BEND_C,
    FLAT_LENGTH,
    INNER_ROLL_END,
    INNER_ROLL_R,
    INNER_ROLL_START,
    INNER_TAB_END,
    INNER_TAB_START,
    INNER_TOP,
    INSIDE_BEND_R,
    LIP_W,
    LOW_W,
    OUTER_ROLL_END,
    OUTER_ROLL_START,
    OUTER_TAB_END,
    OUTER_TAB_R,
    OUTER_TAB_START,
    OUTER_TOP,
    OUTSIDE_BEND_R,
    PIN_HOLE_DIA,
    PIN_HOLE_L,
    PIN_HOLE_ZL,
    ROLL_C_L,
    ROLL_TURN_DEG,
    ROOT_R,
    ROUND_C_L,
    ROUND_R,
    SCREW_HOLE_DIA,
    SCREW_HOLE_X,
    SCREW_HOLE_Y,
    SHEET_T,
    TAB_C_L,
    TAB_TURN_DEG,
    TAPER_L,
    V_ARM_ON_EAR,
    V_ARM_PRISM,
    V_L,
    V_PIN_HOLE,
    V_ROOT_FILL,
    V_ROUND_CUT,
    V_SCREW_HOLES,
    V_TAPER_CUT,
    VOLUME,
    WIDTH,
    Z_FRONT,
    z_local,
)
from pd_latch_hook_spec import (
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    FAR_FACE_POINT,
    FLAT_BEND_CALLOUTS,
    FLAT_BEND_PROPERTIES,
    FLAT_PATTERN_NOTE,
    FLAT_SKETCH,
    FORMED_DIMENSIONS,
    FORMED_TOL,
    ISOMETRIC_VIEW_NOTE,
    REFERENCE_SKETCHES,
    UNIT,
)

PART_NAME = "pd-latch-hook"
MATERIAL = "Brass"  # C26000 half hard (the registry row names it)
DRAWING_PROPERTIES = {
    "Manufacturing Notes": DRAWING_NOTES,
    "Isometric View Note": ISOMETRIC_VIEW_NOTE,
    "Flat Pattern Note": FLAT_PATTERN_NOTE,
    **{
        FLAT_BEND_PROPERTIES[key]: FLAT_BEND_CALLOUTS[key]
        for key in ("bend", "roll", "tab")
    },
}

# The L section in Top-Plane sketch coordinates (x, -z), from the base's -X
# underside corner round to the base's top: segment 0 prints the base length,
# 1 the ear height, 2 the ear's thickness, 3 the ear's inside height; the
# last horizontal and vertical close the chain.  Vertex 1 is the origin.
_L_POINTS = [
    (-BASE_LENGTH, 0.0),
    (0.0, 0.0),
    (0.0, -EAR_HEIGHT),
    (-SHEET_T, -EAR_HEIGHT),
    (-SHEET_T, -SHEET_T),
    (-BASE_LENGTH, -SHEET_T),
]
V_SHARP_L = (BASE_LENGTH + EAR_HEIGHT - SHEET_T) * SHEET_T * WIDTH

# The arm's far (+U) face where the pin crosses it (FAR_FACE_POINT, the
# spec's): the outer straight is split there so the sheet locates the
# latching face from the origin.
ARM_FRONT_Z = z_local(Z_FRONT)  # the front edge above the taper: 5.588 (.22)

# Right-Plane sketches: sketch (x, y) = (-Z, Y).
_TAPER_POINTS = [
    (-ARM_FRONT_Z, 0.0),  # A: the front edge at the ear's lower edge
    (-ARM_FRONT_Z, TAPER_L[0]),  # B: the taper's start
    (-ARM_Z0, TAPER_L[1]),  # C: the taper's end, on the low front edge
    (-ARM_Z0 + 1.0, TAPER_L[1]),  # D: 1.0 behind the arm's front face
    (-ARM_Z0 + 1.0, 0.0),  # E
]
_ROUND_C = (-ROUND_C_L[1], ROUND_C_L[0])
_ROUND_OVERRUN = 1.0  # the cut's margin past the band edges and the tab end
_ROUND_BOTTOM = min(OUTER_TAB_END[1], INNER_TAB_END[1]) - _ROUND_OVERRUN

# Pin-hole revolve profile on PinHolePlane (sketch (x, y) = (X, Y)): axis along
# U through hole center, rectangle to hole radius along +N, extending 2 mm each
# way along U to clear the strip.
_PIN_HALF_RUN = 2.0
_PIN_AXIS = (
    (
        PIN_HOLE_L[0] - _PIN_HALF_RUN * ARM_U[0],
        PIN_HOLE_L[1] - _PIN_HALF_RUN * ARM_U[1],
    ),
    (
        PIN_HOLE_L[0] + _PIN_HALF_RUN * ARM_U[0],
        PIN_HOLE_L[1] + _PIN_HALF_RUN * ARM_U[1],
    ),
)
_PIN_R = PIN_HOLE_DIA / 2.0
_PIN_PROFILE = [
    _PIN_AXIS[0],
    _PIN_AXIS[1],
    (_PIN_AXIS[1][0] + _PIN_R * ARM_N[0], _PIN_AXIS[1][1] + _PIN_R * ARM_N[1]),
    (_PIN_AXIS[0][0] + _PIN_R * ARM_N[0], _PIN_AXIS[0][1] + _PIN_R * ARM_N[1]),
]

# The flat pattern, Right-Plane sketch (x, y): x across the blank from the
# ear's top edge (FLAT_GAP right of the part) to the base's -X end, y along
# the arm from the ear's lower edge (y = 0, the blank's low-Y edge).
FLAT_GAP = 20.0
_FLAT_FRONT = FLAT_GAP + EAR_HEIGHT - ARM_FRONT_Z  # the arm's front edge
_FLAT_LOW = FLAT_GAP + LOW_W  # the front edge below the taper
_FLAT_ROUND_C = (FLAT_GAP + ROUND_R, -(DEV_TIP - ROUND_R))
_FLAT = {
    "top_rear": (FLAT_GAP, WIDTH),
    "top_end": (FLAT_GAP + FLAT_LENGTH, WIDTH),
    "low_end": (FLAT_GAP + FLAT_LENGTH, 0.0),
    "root_start": (_FLAT_FRONT + ROOT_R, 0.0),
    "root_c": (_FLAT_FRONT + ROOT_R, -ROOT_R),
    "root_end": (_FLAT_FRONT, -ROOT_R),
    "taper_start": (_FLAT_FRONT, -DEV_TAPER[0]),
    "taper_end": (_FLAT_LOW, -DEV_TAPER[1]),
    "round_front": (_FLAT_LOW, _FLAT_ROUND_C[1]),
    "round_rear": (FLAT_GAP, _FLAT_ROUND_C[1]),
}
if abs(_FLAT_LOW - _FLAT_FRONT - LIP_W) > 1e-9:
    raise AssertionError("the flat's taper does not step the front edge by LIP_W")
# The bend centrelines: the ear's bend across the blank, the low edge to the
# top; the roll's across the arm below the taper, the rear edge to the low
# front edge; the tab's a chord of the full round (the round trims the tab).
_TAB_HALF = math.sqrt(ROUND_R**2 - (DEV_TAB_C + _FLAT_ROUND_C[1]) ** 2)
_FLAT_BENDS = {
    "bend": ((FLAT_GAP + FLAT_BEND_C, 0.0), (FLAT_GAP + FLAT_BEND_C, WIDTH)),
    "roll": ((FLAT_GAP, -DEV_ROLL_C), (_FLAT_LOW, -DEV_ROLL_C)),
    "tab": (
        (_FLAT_ROUND_C[0] - _TAB_HALF, -DEV_TAB_C),
        (_FLAT_ROUND_C[0] + _TAB_HALF, -DEV_TAB_C),
    ),
}
if not (
    _FLAT["root_start"][0] < FLAT_GAP + FLAT_BEND_C < _FLAT["low_end"][0]
    and DEV_TAPER[1] < DEV_ROLL_C < -_FLAT_ROUND_C[1] < DEV_TAB_C < DEV_TIP
):
    raise AssertionError("a flat-pattern bend centreline leaves its edges")


def _relate(adapter, rows) -> None:
    """Apply ``(label, first, second, relation)`` sketch relations."""
    for label, first, second, relation in rows:
        check(label, adapter.add_sketch_constraint(first, second, relation))


def _arm_profile(adapter) -> SketchDims:
    """Draw and fully define the arm Front-plane outline (48 DOF) plus its
    vertical roll-angle reference centerline (4 DOF) and radial tab-angle
    reference centerlines (8 DOF).

    Outline constraints: 11 joins (22), horizontal top and two verticals (3),
    six tangencies (6), collinear outer straight halves (1), concentric arc
    pairs (4), parallel inner straight (1), radial tab end (1), and ten
    driving dimensions (thickness, top height, roll start, inside roll radius,
    far-face X/Y, straight length, inside tab radius, tab-end X).  The
    vertical reference centerline at OUTER_ROLL_END (coincident start,
    vertical, horizontal end with FAR_FACE_POINT) carries the driven angular
    dimension RollAngle (32.6 deg), and the two radial reference centerlines
    from outer_tab.center to outer_tab.start and outer_tab.end carry the
    driven angular dimension TabAngle (35 deg).  ``add_arc`` runs CCW.
    """
    dims = SketchDims()
    set_sketch_direct_db(adapter, True)
    top = check("arm top", adapter.add_line(*INNER_TOP, *OUTER_TOP))
    outer_v = check(
        "arm outer vertical", adapter.add_line(*OUTER_TOP, *OUTER_ROLL_START)
    )
    outer_roll = check(
        "outer roll",
        adapter.add_arc(*ROLL_C_L, *OUTER_ROLL_END, *OUTER_ROLL_START),
    )
    outer_upper = check(
        "outer straight above the pin",
        adapter.add_line(*OUTER_ROLL_END, *FAR_FACE_POINT),
    )
    outer_lower = check(
        "outer straight below the pin",
        adapter.add_line(*FAR_FACE_POINT, *OUTER_TAB_START),
    )
    outer_tab = check(
        "inside tab", adapter.add_arc(*TAB_C_L, *OUTER_TAB_START, *OUTER_TAB_END)
    )
    end = check("tab end", adapter.add_line(*OUTER_TAB_END, *INNER_TAB_END))
    inner_tab = check(
        "outside tab", adapter.add_arc(*TAB_C_L, *INNER_TAB_START, *INNER_TAB_END)
    )
    inner_straight = check(
        "inner straight", adapter.add_line(*INNER_TAB_START, *INNER_ROLL_END)
    )
    inner_roll = check(
        "inner roll",
        adapter.add_arc(*ROLL_C_L, *INNER_ROLL_END, *INNER_ROLL_START),
    )
    inner_v = check(
        "arm inner vertical", adapter.add_line(*INNER_ROLL_START, *INNER_TOP)
    )
    set_sketch_direct_db(adapter, False)
    _relate(
        adapter,
        (
            ("top-outer join", f"{top}.end", f"{outer_v}.start", "coincident"),
            ("vertical-roll join", f"{outer_v}.end", f"{outer_roll}.end", "coincident"),
            (
                "roll-straight join",
                f"{outer_roll}.start",
                f"{outer_upper}.start",
                "coincident",
            ),
            (
                "far-face split",
                f"{outer_upper}.end",
                f"{outer_lower}.start",
                "coincident",
            ),
            (
                "straight-tab join",
                f"{outer_lower}.end",
                f"{outer_tab}.start",
                "coincident",
            ),
            ("tab-end join", f"{outer_tab}.end", f"{end}.start", "coincident"),
            ("end-outside tab join", f"{end}.end", f"{inner_tab}.end", "coincident"),
            (
                "outside tab-straight join",
                f"{inner_tab}.start",
                f"{inner_straight}.start",
                "coincident",
            ),
            (
                "straight-inner roll join",
                f"{inner_straight}.end",
                f"{inner_roll}.start",
                "coincident",
            ),
            (
                "inner roll-vertical join",
                f"{inner_roll}.end",
                f"{inner_v}.start",
                "coincident",
            ),
            ("vertical-top join", f"{inner_v}.end", f"{top}.start", "coincident"),
            ("arm top horizontal", top, None, "horizontal"),
            ("outer vertical", outer_v, None, "vertical"),
            ("inner vertical", inner_v, None, "vertical"),
            ("outer roll tangent to the vertical", outer_roll, outer_v, "tangent"),
            ("outer roll tangent to the straight", outer_roll, outer_upper, "tangent"),
            ("inside tab tangent to the straight", outer_tab, outer_lower, "tangent"),
            ("inner roll tangent to the vertical", inner_roll, inner_v, "tangent"),
            (
                "inner roll tangent to the straight",
                inner_roll,
                inner_straight,
                "tangent",
            ),
            (
                "outside tab tangent to the straight",
                inner_tab,
                inner_straight,
                "tangent",
            ),
            ("outer straight one line", outer_upper, outer_lower, "collinear"),
            (
                "roll arcs concentric",
                f"{outer_roll}.center",
                f"{inner_roll}.center",
                "coincident",
            ),
            (
                "tab arcs concentric",
                f"{outer_tab}.center",
                f"{inner_tab}.center",
                "coincident",
            ),
            ("straights parallel", inner_straight, outer_upper, "parallel"),
            ("tab end radial", f"{outer_tab}.center", end, "coincident"),
        ),
    )
    check(
        "arm thickness",
        adapter.add_sketch_dimension(top, None, "linear", SHEET_T),
    )
    dims.record("ArmT", '"SheetT"')
    anchor_point_to_origin(
        adapter, f"{outer_v}.start", *OUTER_TOP, "arm top at the ear's top"
    )
    dims.record("ArmTop", '"Width"')
    dimension_between(
        adapter,
        "origin",
        f"{outer_v}.end",
        "vertical_distance",
        -OUTER_ROLL_START[1],
        "roll start below the ear",
    )
    dims.record("RollStart")
    check(
        "inside roll radius",
        adapter.add_sketch_dimension(inner_roll, None, "radial", INNER_ROLL_R),
    )
    dims.record("RollR")
    dimension_between(
        adapter,
        "origin",
        f"{outer_upper}.end",
        "horizontal_distance",
        -FAR_FACE_POINT[0],
        "far face at the pin, X",
    )
    dims.record("FaceX")
    dimension_between(
        adapter,
        "origin",
        f"{outer_upper}.end",
        "vertical_distance",
        -FAR_FACE_POINT[1],
        "far face at the pin, Y",
    )
    dims.record("FaceY")
    dimension_between(
        adapter,
        f"{outer_upper}.start",
        f"{outer_lower}.end",
        "distance",
        math.dist(OUTER_ROLL_END, OUTER_TAB_START),
        "straight from roll to tab",
    )
    dims.record("StraightLen")
    check(
        "inside tab radius",
        adapter.add_sketch_dimension(outer_tab, None, "radial", OUTER_TAB_R),
    )
    dims.record("TabR")
    dimension_between(
        adapter,
        "origin",
        f"{outer_tab}.end",
        "horizontal_distance",
        -OUTER_TAB_END[0],
        "tab end X",
    )
    dims.record("TabEndX")
    # Driven angular dimension between a vertical reference centerline at
    # OUTER_ROLL_END and the straight run (32.6°, title block ±1°): both rays
    # leave OUTER_ROLL_END downward, so the wedge between them is the exact
    # acute roll turn angle.
    set_sketch_direct_db(adapter, True)
    try:
        roll_ref = check(
            "roll angle vertical reference",
            adapter.add_centerline(
                OUTER_ROLL_END[0],
                OUTER_ROLL_END[1],
                OUTER_ROLL_END[0],
                FAR_FACE_POINT[1],
            ),
        )
    finally:
        set_sketch_direct_db(adapter, False)
    _relate(
        adapter,
        (
            (
                "roll reference at roll end",
                f"{roll_ref}.start",
                f"{outer_upper}.start",
                "coincident",
            ),
            ("roll reference vertical", roll_ref, None, "vertical"),
            (
                "roll reference ends at far face Y",
                f"{roll_ref}.end",
                f"{outer_upper}.end",
                "horizontal_points",
            ),
        ),
    )
    half_roll = math.radians(ROLL_TURN_DEG / 2.0)
    add_angular_reference_dimension(
        adapter,
        roll_ref,
        outer_upper,
        (
            OUTER_ROLL_END[0] - 15.0 * math.sin(half_roll),
            OUTER_ROLL_END[1] - 15.0 * math.cos(half_roll),
        ),
        "RollAngle",
        expected_degrees=ROLL_TURN_DEG,
    )
    dims.record("RollAngle")
    # Driven angular dimension across the inside tab arc (35°, title block
    # ±1°): two radial reference centerlines leaving outer_tab.center to
    # outer_tab.start and outer_tab.end share the arc's centre, so the wedge
    # between them is the exact acute tab turn angle.
    set_sketch_direct_db(adapter, True)
    try:
        tab_ref_start = check(
            "tab angle start radial reference",
            adapter.add_centerline(*TAB_C_L, *OUTER_TAB_START),
        )
        tab_ref_end = check(
            "tab angle end radial reference",
            adapter.add_centerline(*TAB_C_L, *OUTER_TAB_END),
        )
    finally:
        set_sketch_direct_db(adapter, False)
    _relate(
        adapter,
        (
            (
                "tab start ref at tab center",
                f"{tab_ref_start}.start",
                f"{outer_tab}.center",
                "coincident",
            ),
            (
                "tab start ref at tab start",
                f"{tab_ref_start}.end",
                f"{outer_tab}.start",
                "coincident",
            ),
            (
                "tab end ref at tab center",
                f"{tab_ref_end}.start",
                f"{outer_tab}.center",
                "coincident",
            ),
            (
                "tab end ref at tab end",
                f"{tab_ref_end}.end",
                f"{outer_tab}.end",
                "coincident",
            ),
        ),
    )
    # Place TabAngle in the right-hand (-32.56 deg .. +2.44 deg) vertical-angle
    # wedge opposite the arc so it sits in open space right of TAB_C_L, clear
    # of the TabR leader on the left.
    mid_tab_rad = (
        math.atan2(OUTER_TAB_START[1] - TAB_C_L[1], OUTER_TAB_START[0] - TAB_C_L[0])
        + math.radians(TAB_TURN_DEG / 2.0)
        - math.pi
    )
    add_angular_reference_dimension(
        adapter,
        tab_ref_start,
        tab_ref_end,
        (
            TAB_C_L[0] + 13.5 * math.cos(mid_tab_rad),
            TAB_C_L[1] + 13.5 * math.sin(mid_tab_rad),
        ),
        "TabAngle",
        expected_degrees=TAB_TURN_DEG,
    )
    dims.record("TabAngle")
    return dims


def _add_radial_reference_dimension(
    adapter: Any,
    arc: str,
    text_xy: tuple[float, float],
    label: str,
    *,
    expected_mm: float,
) -> Any:
    """Create and verify a driven radial dimension on a sketch arc."""
    from solidworks_mcp.adapters import sw_type_info as _sw_type_info
    from solidworks_mcp.adapters.solidworks.sketch import _select_sketch_entities

    model = adapter.currentModel
    model.ClearSelection2(True)
    _select_sketch_entities(adapter, [arc], 0)
    extension = _sw_type_info.early_bound_or_flag(
        model.Extension, "IModelDocExtension", "AddSpecificDimension"
    )
    display, status = extension.AddSpecificDimension(
        text_xy[0] / 1000.0,
        text_xy[1] / 1000.0,
        0.0,
        5,  # swDimensionType_e.swRadialDimension
        0,
    )
    model.ClearSelection2(True)
    if display is None:
        raise RuntimeError(f"{label}: AddSpecificDimension(radial) failed ({status})")
    display = _early_bound(display, "IDisplayDimension")
    dimension = _early_bound(display.GetDimension2(0), "IDimension")
    dimension.DrivenState = 1  # swDimensionDrivenState_e.swDimensionDriven
    if int(_read_member(dimension, "DrivenState")) != 1:
        raise RuntimeError(f"{label}: radial dimension did not become driven")
    actual_mm = abs(float(_read_member(dimension, "SystemValue")) * 1000.0)
    if abs(actual_mm - expected_mm) > 1e-4:
        raise RuntimeError(
            f"{label}: radial dimension measured {actual_mm:.6f} mm, expected {expected_mm:.6f} mm"
        )
    return display


def _flat_blank(adapter) -> SketchDims:
    """The flat pattern in the open Right-plane sketch: its outline ordinary
    sketch geometry, so the drawing draws it continuous (the chain font of
    construction geometry broke its short edges apart), and the three bend
    centrelines construction (chain) lines.

    50 DOF: 9 joins (18); six horizontals/verticals (6); four tangencies (4);
    the blank's top corner anchored (2); its length and width, the root
    relief radius, the arm's two widths, the taper's two developed stations
    and the full round's centre (8); each bend centreline's two ends on its
    edges, its direction and its station (12).
    """
    dims = SketchDims()
    p = _FLAT
    set_sketch_direct_db(adapter, True)
    top = check("flat top edge", adapter.add_line(*p["top_rear"], *p["top_end"]))
    base_end = check(
        "flat base end", adapter.add_line(*p["top_end"], *p["low_end"])
    )
    low = check(
        "flat low edge", adapter.add_line(*p["low_end"], *p["root_start"])
    )
    root = check(
        "flat root relief",
        adapter.add_arc(*p["root_c"], *p["root_start"], *p["root_end"]),
    )
    front = check(
        "flat front edge", adapter.add_line(*p["root_end"], *p["taper_start"])
    )
    taper = check(
        "flat taper", adapter.add_line(*p["taper_start"], *p["taper_end"])
    )
    low_front = check(
        "flat low front edge",
        adapter.add_line(*p["taper_end"], *p["round_front"]),
    )
    tip = check(
        "flat full round",
        adapter.add_arc(*_FLAT_ROUND_C, *p["round_rear"], *p["round_front"]),
    )
    rear = check(
        "flat rear edge", adapter.add_line(*p["round_rear"], *p["top_rear"])
    )
    bends = {
        name: check(f"flat {name} centreline", adapter.add_centerline(*a, *b))
        for name, (a, b) in _FLAT_BENDS.items()
    }
    set_sketch_direct_db(adapter, False)
    _relate(
        adapter,
        (
            ("flat top-end join", f"{top}.end", f"{base_end}.start", "coincident"),
            ("flat end-low join", f"{base_end}.end", f"{low}.start", "coincident"),
            ("flat low-root join", f"{low}.end", f"{root}.start", "coincident"),
            ("flat root-front join", f"{root}.end", f"{front}.start", "coincident"),
            ("flat front-taper join", f"{front}.end", f"{taper}.start", "coincident"),
            ("flat taper-low join", f"{taper}.end", f"{low_front}.start", "coincident"),
            ("flat low-round join", f"{low_front}.end", f"{tip}.end", "coincident"),
            ("flat round-rear join", f"{tip}.start", f"{rear}.start", "coincident"),
            ("flat rear-top join", f"{rear}.end", f"{top}.start", "coincident"),
            ("flat top horizontal", top, None, "horizontal"),
            ("flat base end vertical", base_end, None, "vertical"),
            ("flat low edge horizontal", low, None, "horizontal"),
            ("flat front edge vertical", front, None, "vertical"),
            ("flat low front edge vertical", low_front, None, "vertical"),
            ("flat rear edge vertical", rear, None, "vertical"),
            ("flat root tangent to the low edge", root, low, "tangent"),
            ("flat root tangent to the front edge", root, front, "tangent"),
            ("flat round tangent to the front edge", tip, low_front, "tangent"),
            ("flat round tangent to the rear edge", tip, rear, "tangent"),
            (
                "flat bend line on the low edge",
                f"{bends['bend']}.start",
                low,
                "coincident",
            ),
            (
                "flat bend line on the top edge",
                f"{bends['bend']}.end",
                top,
                "coincident",
            ),
            ("flat bend line vertical", bends["bend"], None, "vertical"),
            (
                "flat roll line on the rear edge",
                f"{bends['roll']}.start",
                rear,
                "coincident",
            ),
            (
                "flat roll line on the low front edge",
                f"{bends['roll']}.end",
                low_front,
                "coincident",
            ),
            ("flat roll line horizontal", bends["roll"], None, "horizontal"),
            ("flat tab line on the round", f"{bends['tab']}.start", tip, "coincident"),
            (
                "flat tab line across the round",
                f"{bends['tab']}.end",
                tip,
                "coincident",
            ),
            ("flat tab line horizontal", bends["tab"], None, "horizontal"),
        ),
    )
    anchor_point_to_origin(
        adapter, f"{top}.start", *p["top_rear"], "flat blank beside the part"
    )
    dims.record(None)
    dims.record(None)
    check(
        "flat length",
        adapter.add_sketch_dimension(top, None, "linear", FLAT_LENGTH),
    )
    dims.record("FlatLength")
    check(
        "flat width",
        adapter.add_sketch_dimension(base_end, None, "linear", WIDTH),
    )
    dims.record("FlatWidth", '"Width"')
    check(
        "flat root relief radius",
        adapter.add_sketch_dimension(root, None, "radial", ROOT_R),
    )
    dims.record("FlatRootR", '"RootR"')
    dimension_between(
        adapter,
        f"{top}.start",
        f"{front}.start",
        "horizontal_distance",
        _FLAT_FRONT - FLAT_GAP,
        "flat arm width",
    )
    dims.record("FlatArmW", '"EarHeight" - "ArmFrontZ"')
    dimension_between(
        adapter,
        f"{top}.start",
        f"{low_front}.start",
        "horizontal_distance",
        LOW_W,
        "flat low width",
    )
    dims.record("FlatLowW", '"EarHeight" - "ArmLowZ"')
    for name, ref, value in (
        ("DevTaper1", f"{front}.end", DEV_TAPER[0]),
        ("DevTaper2", f"{taper}.end", DEV_TAPER[1]),
        ("DevRoundC", f"{tip}.center", -_FLAT_ROUND_C[1]),
    ):
        dimension_between(
            adapter, f"{base_end}.end", ref, "vertical_distance", value, name
        )
        dims.record(name)
    dimension_between(
        adapter,
        f"{top}.start",
        f"{bends['bend']}.end",
        "horizontal_distance",
        FLAT_BEND_C,
        "flat bend centreline",
    )
    dims.record("FlatBendC")
    # Each from the line's front (+x) end, so its extension line runs clear
    # of the blank: the roll's from the stations' baseline, the tab's chained
    # on from the full round's centre (sharing that station's extension).
    for name, ref, line, value in (
        ("FlatRollC", f"{base_end}.end", bends["roll"], DEV_ROLL_C),
        ("FlatTabC", f"{tip}.center", bends["tab"], DEV_TAB_C + _FLAT_ROUND_C[1]),
    ):
        dimension_between(
            adapter, ref, f"{line}.end", "vertical_distance", value, name
        )
        dims.record(name)
    # Driven radial dimension on the true-shape semicircular tip so the sheet
    # prints (R.225) FULL ROUND on the flat pattern rather than the formed view.
    _add_radial_reference_dimension(
        adapter,
        tip,
        (_FLAT_ROUND_C[0] - 12.0, _FLAT_ROUND_C[1] - 3.0),
        "FlatRoundR",
        expected_mm=ROUND_R,
    )
    dims.record("FlatRoundR")
    return dims


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        ExtrusionParameters,
        RevolveParameters,
    )

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches.
    for name, value in (
        ("SheetT", SHEET_T),
        ("Width", WIDTH),
        ("BaseLength", BASE_LENGTH),
        ("EarHeight", EAR_HEIGHT),
        ("InsideBendR", INSIDE_BEND_R),
        ("ArmLowZ", ARM_Z0),
        ("ArmFrontZ", ARM_FRONT_Z),
        ("RootR", ROOT_R),
        ("ScrewHoleX1", -SCREW_HOLE_X[0]),
        ("ScrewHoleX2", -SCREW_HOLE_X[1]),
        ("ScrewHoleY", SCREW_HOLE_Y),
        ("ScrewHoleDia", SCREW_HOLE_DIA),
        ("PinHoleDia", PIN_HOLE_DIA),
        ("PinHoleZ", PIN_HOLE_ZL),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # --- Base and ear: one Top-plane section extruded +Y by the width.
    profile = SketchDims()
    check("create_sketch base and ear", adapter.create_sketch("Top"))
    lines = add_line_chain(adapter, _L_POINTS)
    define_rectilinear_chain(
        adapter,
        lines,
        _L_POINTS,
        anchor=1,
        label="base and ear L",
        dims=profile,
        names=["BaseLength", "EarHeight", "EarT", "EarInside"],
        drives=[
            '"BaseLength"',
            '"EarHeight"',
            '"SheetT"',
            '"EarHeight" - "SheetT"',
        ],
    )
    ensure_fully_defined(adapter, "base and ear profile")
    check("exit_sketch base and ear", adapter.exit_sketch())
    name_last_feature(adapter, "BaseEarProfile")
    drive_jobs += profile.apply(adapter, "BaseEarProfile")
    check(
        "extrude base and ear",
        adapter.create_extrusion(ExtrusionParameters(depth=WIDTH)),
    )
    name_last_feature(adapter, "BaseEar")
    width_dim = name_dimensions(adapter, "BaseEar", ["Width"])
    drive_jobs.append((width_dim[0], '"Width"'))
    volume_check(adapter, "sharp L", V_SHARP_L, 0.005 * V_SHARP_L)

    # The bend: the inside radius in the re-entrant corner, the outside one
    # (inside plus the sheet) on the outer corner, about one centre.
    check(
        "fillet inside bend",
        adapter.add_fillet(INSIDE_BEND_R, [[-SHEET_T, WIDTH / 2.0, SHEET_T]]),
    )
    name_last_feature(adapter, "InsideBend")
    inside = name_dimensions(adapter, "InsideBend", ["InsideBendR"])
    drive_jobs.append((inside[0], '"InsideBendR"'))
    check(
        "fillet outside bend",
        adapter.add_fillet(OUTSIDE_BEND_R, [[0.0, WIDTH / 2.0, 0.0]]),
    )
    name_last_feature(adapter, "OutsideBend")
    outside = name_dimensions(adapter, "OutsideBend", ["OutsideBendR"])
    drive_jobs.append((outside[0], '"InsideBendR" + "SheetT"'))
    expected = V_L
    volume_check(adapter, "bent L", expected, 0.005 * V_L)

    # --- The arm: its Front-plane outline over the z band, from a start
    # offset.  Its top (y 0..WIDTH) lies inside the ear, already solid.
    check("create_sketch arm", adapter.create_sketch("Front"))
    arm = _arm_profile(adapter)
    ensure_fully_defined(adapter, "arm profile")
    check("exit_sketch arm", adapter.exit_sketch())
    name_last_feature(adapter, "ArmProfile")
    drive_jobs += arm.apply(adapter, "ArmProfile")
    extrude_at_offset(adapter, ARM_Z1 - ARM_Z0, ARM_Z0)
    name_last_feature(adapter, "Arm")
    # Offset bosses expose depth first and start offset second.
    band_dim, low_dim = name_dimensions(adapter, "Arm", ["ArmBand", "ArmLowZ"])
    drive_jobs += [
        (band_dim, '"EarHeight" - "ArmLowZ"'),
        (low_dim, '"ArmLowZ"'),
    ]
    expected += V_ARM_PRISM - V_ARM_ON_EAR
    volume_check(adapter, "arm", expected, 0.005 * expected)

    # --- The taper: the front edge 1.588 forward of the guide-lock screw heads
    # down to TAPER_L[0], then out to the low band at TAPER_L[1].  Cut
    # through along X; the region stops at the ear's lower edge (y = 0).
    taper = SketchDims()
    check("create_sketch taper", adapter.create_sketch("Right"))
    taper_lines = add_line_chain(adapter, _TAPER_POINTS)
    a, _slope, c, d, e = taper_lines
    _relate(
        adapter,
        (
            ("taper front edge vertical", a, None, "vertical"),
            ("taper end horizontal", c, None, "horizontal"),
            ("taper back vertical", d, None, "vertical"),
            ("taper top horizontal", e, None, "horizontal"),
        ),
    )
    anchor_point_to_origin(
        adapter, f"{a}.start", *_TAPER_POINTS[0], "front edge at the ear"
    )
    taper.record("ArmFrontZ", '"ArmFrontZ"')
    dimension_between(
        adapter,
        f"{a}.start",
        f"{a}.end",
        "vertical_distance",
        -TAPER_L[0],
        "taper start below the ear",
    )
    taper.record("TaperY1")
    dimension_between(
        adapter,
        "origin",
        f"{c}.start",
        "horizontal_distance",
        ARM_Z0,
        "taper end on the low front edge",
    )
    taper.record("TaperLowZ", '"ArmLowZ"')
    dimension_between(
        adapter,
        f"{a}.start",
        f"{c}.start",
        "vertical_distance",
        -TAPER_L[1],
        "taper end below the ear",
    )
    taper.record("TaperY2")
    check(
        "taper cut margin",
        adapter.add_sketch_dimension(
            c, None, "linear", _TAPER_POINTS[3][0] - _TAPER_POINTS[2][0]
        ),
    )
    taper.record("TaperMargin")
    ensure_fully_defined(adapter, "taper profile")
    check("exit_sketch taper", adapter.exit_sketch())
    name_last_feature(adapter, "TaperProfile")
    drive_jobs += taper.apply(adapter, "TaperProfile")
    check(
        "cut taper",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=4.0 * (BBOX_X[1] - BBOX_X[0]), both_directions=True
            )
        ),
    )
    name_last_feature(adapter, "Taper")
    expected -= V_TAPER_CUT
    volume_check(adapter, "taper", expected, 0.03 * V_TAPER_CUT)

    # --- The root relief: the inside corner where the front edge meets the
    # ear's lower edge, across the strip.
    check(
        "fillet root relief",
        adapter.add_fillet(ROOT_R, [[-SHEET_T / 2.0, 0.0, ARM_FRONT_Z]]),
    )
    name_last_feature(adapter, "RootRelief")
    root = name_dimensions(adapter, "RootRelief", ["RootR"])
    drive_jobs.append((root[0], '"RootR"'))
    expected += V_ROOT_FILL
    volume_check(adapter, "root relief", expected, 0.1 * V_ROOT_FILL + 0.05)

    # --- The full round at the tip, seen along X: everything below the
    # round's centre outside its lower half-circle, cut through along X.
    rnd = SketchDims()
    check("create_sketch round", adapter.create_sketch("Right"))
    rear_x = _ROUND_C[0] - ROUND_R
    front_x = _ROUND_C[0] + ROUND_R
    set_sketch_direct_db(adapter, True)
    arc = check(
        "full round",
        adapter.add_arc(*_ROUND_C, rear_x, _ROUND_C[1], front_x, _ROUND_C[1]),
    )
    set_sketch_direct_db(adapter, False)
    round_lines = add_line_chain(
        adapter,
        [
            (rear_x, _ROUND_C[1]),
            (rear_x - _ROUND_OVERRUN, _ROUND_C[1]),
            (rear_x - _ROUND_OVERRUN, _ROUND_BOTTOM),
            (front_x + _ROUND_OVERRUN, _ROUND_BOTTOM),
            (front_x + _ROUND_OVERRUN, _ROUND_C[1]),
            (front_x, _ROUND_C[1]),
        ],
        close=False,
    )
    rear_lip, rear_side, bottom, front_side, front_lip = round_lines
    _relate(
        adapter,
        (
            ("round-rear lip join", f"{arc}.start", f"{rear_lip}.start", "coincident"),
            ("round-front lip join", f"{arc}.end", f"{front_lip}.end", "coincident"),
            ("rear lip horizontal", rear_lip, None, "horizontal"),
            ("rear side vertical", rear_side, None, "vertical"),
            ("round cut bottom horizontal", bottom, None, "horizontal"),
            ("front side vertical", front_side, None, "vertical"),
            ("front lip horizontal", front_lip, None, "horizontal"),
            (
                "round's centre level with its rear end",
                f"{arc}.center",
                f"{arc}.start",
                "horizontal_points",
            ),
            (
                "round's centre level with its front end",
                f"{arc}.center",
                f"{arc}.end",
                "horizontal_points",
            ),
        ),
    )
    check(
        "full round radius",
        adapter.add_sketch_dimension(arc, None, "radial", ROUND_R),
    )
    rnd.record("RoundR", '("EarHeight" - "ArmLowZ") / 2')
    anchor_point_to_origin(
        adapter, f"{arc}.center", *_ROUND_C, "full round centre"
    )
    rnd.record("RoundZ", '("EarHeight" + "ArmLowZ") / 2')
    rnd.record("RoundY")
    for name, line, value in (
        ("RoundRearLip", rear_lip, _ROUND_OVERRUN),
        ("RoundFrontLip", front_lip, _ROUND_OVERRUN),
        ("RoundDepth", rear_side, _ROUND_C[1] - _ROUND_BOTTOM),
    ):
        check(name, adapter.add_sketch_dimension(line, None, "linear", value))
        rnd.record(name)
    ensure_fully_defined(adapter, "round profile")
    check("exit_sketch round", adapter.exit_sketch())
    name_last_feature(adapter, "RoundProfile")
    drive_jobs += rnd.apply(adapter, "RoundProfile")
    check(
        "cut full round",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=4.0 * (BBOX_X[1] - BBOX_X[0]), both_directions=True
            )
        ),
    )
    name_last_feature(adapter, "Round")
    expected -= V_ROUND_CUT
    volume_check(adapter, "full round", expected, 0.05 * V_ROUND_CUT + 0.1)

    # --- Screw holes, drilled through the base after bending: a Front-plane
    # sketch cut +Z through the sheet.  Both holes' X run from the ear's
    # outer face (the origin); the second hole's Y and size ride the same
    # globals and print once under "2X".
    screws = SketchDims()
    check("create_sketch screw holes", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        SCREW_HOLE_X[0],
        SCREW_HOLE_Y,
        SCREW_HOLE_DIA / 2.0,
        "far screw hole",
        dims=screws,
        names=("ScrewX1", "ScrewY", "ScrewDia"),
        drives=('"ScrewHoleX1"', '"ScrewHoleY"', '"ScrewHoleDia"'),
    )
    define_circle(
        adapter,
        SCREW_HOLE_X[1],
        SCREW_HOLE_Y,
        SCREW_HOLE_DIA / 2.0,
        "near screw hole",
        dims=screws,
        names=("ScrewX2", "ScrewY2", "ScrewDia2"),
        drives=('"ScrewHoleX2"', '"ScrewHoleY"', '"ScrewHoleDia"'),
    )
    ensure_fully_defined(adapter, "screw hole sketch")
    check("exit_sketch screw holes", adapter.exit_sketch())
    name_last_feature(adapter, "ScrewHoleProfile")
    drive_jobs += screws.apply(adapter, "ScrewHoleProfile")
    check(
        "cut screw holes",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=SHEET_T, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "ScrewHoles")
    expected -= V_SCREW_HOLES
    volume_check(adapter, "screw holes", expected, 0.02 * V_SCREW_HOLES)

    # --- The pin hole: a revolve cut about its axis along U, sketched on the
    # plane at the pin's height.  Match-drilled from the pin at assembly; the
    # model holds the geometry's nominal and the sheet prints its size only.
    check(
        "create_plane PinHolePlane",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=PIN_HOLE_ZL
            )
        ),
    )
    name_last_feature(adapter, "PinHolePlane")
    plane_dim = name_dimensions(adapter, "PinHolePlane", ["PinHoleZ"])
    drive_jobs.append((plane_dim[0], '"PinHoleZ"'))
    blank_reference_geometry(adapter, (("PinHolePlane", "PLANE"),))
    pin = SketchDims()
    check("create_sketch pin hole", adapter.create_sketch("PinHolePlane"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "pin hole axis", adapter.add_centerline(*_PIN_AXIS[0], *_PIN_AXIS[1])
    )
    set_sketch_direct_db(adapter, False)
    pin_lines = add_line_chain(adapter, _PIN_PROFILE)
    on_axis, near_end, rim, far_end = pin_lines
    _relate(
        adapter,
        (
            (
                "profile on the axis, start",
                f"{axis}.start",
                f"{on_axis}.start",
                "coincident",
            ),
            ("profile on the axis, end", f"{axis}.end", f"{on_axis}.end", "coincident"),
            ("profile end square to the axis", near_end, on_axis, "perpendicular"),
            ("profile start square to the axis", far_end, on_axis, "perpendicular"),
            ("hole rim parallel to the axis", rim, on_axis, "parallel"),
        ),
    )
    for index, point in enumerate(_PIN_AXIS):
        end_ref = f"{axis}.start" if index == 0 else f"{axis}.end"
        anchor_point_to_origin(adapter, end_ref, *point, f"pin axis end {index}")
        pin.record(None)
        pin.record(None)
    text = (
        _PIN_PROFILE[2][0] + 2.0 * _PIN_R * ARM_N[0],
        _PIN_PROFILE[2][1] + 2.0 * _PIN_R * ARM_N[1],
    )
    add_diametric_linear_dimension(adapter, axis, rim, text, "PinHoleDia")
    pin.record("PinHoleDia", '"PinHoleDia"')
    ensure_fully_defined(adapter, "pin hole profile")
    check("exit_sketch pin hole", adapter.exit_sketch())
    name_last_feature(adapter, "PinHoleProfile")
    drive_jobs += pin.apply(adapter, "PinHoleProfile")
    check(
        "revolve-cut pin hole",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "PinHole")
    expected -= V_PIN_HOLE
    volume_check(adapter, "pin hole", expected, 0.02 * V_PIN_HOLE)
    if abs(expected - VOLUME) > 1e-6:
        raise AssertionError(f"feature gates sum to {expected}, geometry says {VOLUME}")

    # --- The flat pattern: hidden reference sketch, printed by the drawing.
    check("create_sketch flat blank", adapter.create_sketch("Right"))
    flat = _flat_blank(adapter)
    ensure_fully_defined(adapter, "flat blank")
    check("exit_sketch flat blank", adapter.exit_sketch())
    name_last_feature(adapter, FLAT_SKETCH)
    drive_jobs += flat.apply(adapter, FLAT_SKETCH)

    # Apply deferred equations and verify volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven hook (equations neutral)", VOLUME, 0.005 * VOLUME
    )
    bbox_extent_check(adapter, "hook X", "x", BBOX_X[1] - BBOX_X[0], 0.1)
    bbox_extent_check(adapter, "hook Y", "y", BBOX_Y[1] - BBOX_Y[0])
    bbox_extent_check(adapter, "hook Z", "z", BBOX_Z[1] - BBOX_Z[0])

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    # The drilled holes, the width, the inside bend radius, the screw-hole
    # positions (the bar's taps are spotted through them at assembly), and the
    # driven roll and tab bend angles (32.6 deg, 35 deg) take the title block's
    # rows (DRILLED HOLES, .XX, .XXX, angular ±1 deg): no explicit band.
    # RollStart, RollR and TabR carry the one formed band (±.02); StraightLen
    # and TabEndX carry none (the sheet prints them as references), and FaceX /
    # FaceY are unmarked (Note 2 governs the assembly-transferred pin hole).
    for feature_name, dimension_names in FORMED_DIMENSIONS.items():
        for dimension_name in sorted(dimension_names):
            set_dimension_symmetric_tolerance(
                adapter,
                feature_name,
                dimension_name,
                FORMED_TOL,
                display_unit=UNIT,
            )
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # Hidden so no assembly instance renders it; the drawing shows it per view.
    blank_reference_sketches(adapter, REFERENCE_SKETCHES)
    apply_drawing_properties(adapter, PART_NAME, DRAWING_PROPERTIES)
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

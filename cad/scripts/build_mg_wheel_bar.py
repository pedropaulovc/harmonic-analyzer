r"""Reproduction script: magnifying-wheel bar (book ch. 21, pp. 50-51).

The short bar carrying the magnifying-wheel axle and the pen-hanger
strap. M6.8 ch30 8-view pass (user-confirmed): unlike the two full-width
platen rails, this bar spans only ~HALF the frame width -- every plate
shows it clamped at ONE column (the machine +x / west one) with a
free end just past the pen hanger; there is no second clamp on the far
column at this height.

Section .43 tall x .374 deep (decimal-inch sheet, #290; the stations and the
top face's 5.0 mm over the bore row keep the millimetre values other parts
read): the pen-hanger strap's top is flush with the top face, the rest of the
section below the row; the depth is the support-bar stock's (the front faces of
both bars share the machine z -138.9 plane; the 9.5 depth puts the back face on
the front clamp arc's face at -129.4, the same two-piece clamp seat as
build_pd_support_bar.py). 234 long: the clamped end runs 29 past the west
column line (the support-bar idiom -- the clamp-screw stack bar -> front arc ->
back arc needs bar over BOTH ear holes), the free end just past the hanger.
Placed IDENTITY in build_mg_magnifier_assembly at centre x +109 (machine =
local + 109): span -8..+226, covering the wheel axle (+53) and the pen-hanger
strap top with margin.

Holes (all along local Z, the machine front-back axis):
* 1x 3/16 drilled axle bore at local (AXLE_BORE_X, 0) = machine x WHEEL_X, the
  mg-wheel-axle bonded in it (mg_wheel_axle_spec).
* 2x #8 clearance clamp-screw through-holes flanking the column at local
  x 70.5 / 105.5 (the column line crosses the bar at local +88 =
  column +197 - centre +109; ears at +-17.5, _clamp_arc.EAR_HOLE_Z): heads on
  the bar's front face, threading into the back arc -- exactly the support-bar
  stack.
* 2x #4-40 UNC-2B THRU tapped pen-hanger holes on the bore row at local
  x HANGER_SCREW_X (.185 and .585 from the free left end, .400 pitch), taking
  two front-driven MHA-SH-VN-52 fillister screws (owner ruling 2026-11-29,
  operation video 4/4 at 9:30).
* 2x 1/16 x .25 blind alignment pin holes at local x HANGER_PIN_X (.385 from
  the left end, midpoint between the two taps) and drops .125 / .295 below the
  top face, match-drilled through MHA-PN-02 at assembly for two bonded
  MHA-PN-08 pins.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_mg_wheel_bar.py
"""

from __future__ import annotations

import math
import sys

import _telemetry

from _appearance import apply_material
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
    add_line_chain,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _hole_spec import blind_cut_dia_mm
from _holes import SharedCoordinate, blind_hole_volume_mm3, wizard_holes
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import (
    _named_dimension,
    _named_dimensions,
    apply_drawing_precision,
)
from _column_clamp_interface import BAR_DEPTH
from mg_wheel_bar_geom import (
    AXLE_BORE_DIA,
    AXLE_BORE_X,
    BAR_LENGTH,
    BAR_SIDE,
    BAR_TOP_ABOVE_ROW,
    CLAMP_HOLE_DIA,
    CLAMP_HOLE_SPEC,
    CLAMP_HOLE_X,
    CLAMP_STATIONS,
    HANGER_PIN_DROPS,
    HANGER_PIN_HOLE_DEPTH,
    HANGER_PIN_HOLE_DIA,
    HANGER_PIN_SPEC,
    HANGER_PIN_STATION,
    HANGER_PIN_X,
    HANGER_PIN_YS,
    HANGER_SCREW_STATIONS,
    HANGER_SCREW_X,
    HANGER_TAP_DRILL_DIA,
    HANGER_TAP_ROOT_REF_DIA,
    HANGER_TAP_SPEC,
    LEFT_END_X,
    require_hanger_end_wall,
)
import mg_wheel_bar_callouts as callouts
from mg_wheel_bar_spec import (
    AXLE_BORE_LIMITS,
    AXLE_BORE_STATION,
    BORE_ROW_FROM_TOP,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    ISOMETRIC_VIEW_NOTE,
)

PART_NAME = "mg-wheel-bar"
MATERIAL = "Plain Carbon Steel"

# Bar section, hole stations, and standard hole specs live in mg_wheel_bar_geom.
PEN_HANGER_END_WALL = require_hanger_end_wall(
    HANGER_SCREW_X[0], HANGER_TAP_ROOT_REF_DIA
)


TOL_TYPE_LIMIT = 3  # swTolType_e.swTolLIMIT


@_telemetry.traced("dim.mg_wheel_bar.axle_bore_limits")
def _axle_bore_limits(adapter) -> None:
    """Print the axle bore's Ø as its LIMIT pair (mg_wheel_bar_spec.
    AXLE_BORE_LIMITS), the model at the minimum, at the dimension's own places,
    read back (build_mg_wheel_axle._limit_pairs' form)."""
    feature, name = "AxleBoreProfile", "AxleBoreDia"
    label = f"{name}@{feature}"
    low, high = AXLE_BORE_LIMITS
    display, dimension = _named_dimension(adapter, feature, name)
    value = float(dimension.SystemValue) * 1000.0
    if not math.isclose(value, low, abs_tol=1e-6):
        raise RuntimeError(f"{label}: nominal {value:.7f} is not its MIN {low}")
    lower, upper = 0.0, (high - low) / 1000.0
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = TOL_TYPE_LIMIT
    if tolerance.SetValues(lower, upper) is not True:
        raise RuntimeError(f"{label}: LIMIT deviations were rejected")
    if (
        int(tolerance.Type) != TOL_TYPE_LIMIT
        or not math.isclose(float(tolerance.GetMinValue()), lower, abs_tol=1e-12)
        or not math.isclose(float(tolerance.GetMaxValue()), upper, abs_tol=1e-12)
    ):
        raise RuntimeError(f"{label}: LIMIT tolerance readback changed")
    places = DRAWING_PRECISION[feature][name]
    display = _early_bound(display, "IDisplayDimension")
    display.SetPrecision3(-1, -1, places, -1)
    if int(display.GetPrimaryTolPrecision2()) != places:
        raise RuntimeError(f"{label}: LIMIT precision did not persist")
    _telemetry.success(
        f"{label}: LIMIT {high / 25.4:.{places}f}/{low / 25.4:.{places}f} in"
    )


def _as_construction(adapter, entity_id: str, label: str) -> None:
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{label} did not take the construction flag")


@_telemetry.traced("dim.mg_wheel_bar.authored_callouts")
def author_dimension_callouts(adapter) -> None:
    """Write every authored text lane on its source dimension, read it back.

    The drawing only reads these lanes: set from the sheet they would write
    through to this part outside its recipe (#1942).
    """
    for feature, by_name in callouts.authored_text().items():
        displays = _named_dimensions(adapter, feature, set(by_name))
        for name, lanes in by_name.items():
            display, _dimension = displays[name]
            for lane, text in lanes.items():
                display.SetText(lane, text)
                printed = str(display.GetText(lane) or "")
                if callouts.callout_rows(printed) != callouts.callout_rows(text):
                    raise RuntimeError(
                        f"{name}@{feature}: text lane {lane} did not persist: "
                        f"{printed!r}"
                    )


def _author_bore_row(adapter) -> list[tuple[str, str]]:
    """The bore row and alignment-pin station/drop reference dimensions as
    model dimensions (the dt_cone_tip_block reference-sketch pattern):
    construction chains on the Front plane carry baseline HangerStation1,
    HangerStation2, ClampStation1, ClampStation2, ClampRowFromTop, and the
    three REF pin locating dims (HangerPinStation, HangerPinTopDrop1/2)."""
    top_y = BAR_TOP_ABOVE_ROW
    left_xs = (LEFT_END_X, HANGER_SCREW_X[0], HANGER_SCREW_X[1], AXLE_BORE_X)
    right_xs = CLAMP_HOLE_X
    row = SketchDims()
    check("create_sketch bore row", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    try:
        left_rise = check(
            "bore row hanger drop",
            adapter.add_line(HANGER_SCREW_X[0], top_y, HANGER_SCREW_X[0], 0.0),
        )
        right_rise = check(
            "bore row clamp drop",
            adapter.add_line(right_xs[-1], top_y, right_xs[-1], 0.0),
        )
        left_legs = [
            check(
                f"bore row left leg {index}", adapter.add_line(x0, 0.0, x1, 0.0)
            )
            for index, (x0, x1) in enumerate(zip(left_xs, left_xs[1:]))
        ]
        right_legs = [
            check(
                f"bore row right leg {index}", adapter.add_line(x0, 0.0, x1, 0.0)
            )
            for index, (x0, x1) in enumerate(zip(right_xs, right_xs[1:]))
        ]
        pin_station_line = check(
            "bore row pin station",
            adapter.add_line(LEFT_END_X, top_y, HANGER_PIN_X, top_y),
        )
        pin_drop1 = check(
            "bore row pin 1 drop",
            adapter.add_line(HANGER_PIN_X, top_y, HANGER_PIN_X, HANGER_PIN_YS[0]),
        )
        pin_drop2 = check(
            "bore row pin 2 drop",
            adapter.add_line(HANGER_PIN_X, top_y, HANGER_PIN_X, HANGER_PIN_YS[1]),
        )
    finally:
        set_sketch_direct_db(adapter, False)
    for rise, label in (
        (left_rise, "hanger"),
        (right_rise, "clamp"),
        (pin_drop1, "pin 1"),
        (pin_drop2, "pin 2"),
    ):
        _as_construction(adapter, rise, f"bore row {label} drop")
        check(
            f"bore row {label} drop vertical",
            adapter.add_sketch_constraint(rise, None, "vertical"),
        )
    for index, leg in enumerate((*left_legs, *right_legs, pin_station_line)):
        _as_construction(adapter, leg, f"bore row leg {index}")
        check(
            f"bore row leg {index} horizontal",
            adapter.add_sketch_constraint(leg, None, "horizontal"),
        )
    links = [
        (f"{left_rise}.end", f"{left_legs[0]}.end"),
        *(
            (f"{leg}.end", f"{after}.start")
            for leg, after in zip(left_legs, left_legs[1:])
        ),
        *(
            (f"{leg}.end", f"{after}.start")
            for leg, after in zip(right_legs, right_legs[1:])
        ),
        (f"{right_rise}.end", f"{right_legs[-1]}.end"),
        (f"{pin_drop1}.start", f"{pin_station_line}.end"),
        (f"{pin_drop2}.start", f"{pin_station_line}.end"),
    ]
    for index, (point, other) in enumerate(links):
        check(
            f"bore row link {index} coincident",
            adapter.add_sketch_constraint(point, other, "coincident"),
        )
    anchor_point_to_origin(
        adapter, f"{left_legs[0]}.start", LEFT_END_X, 0.0, "bar left end on the row"
    )
    row.record("RowStartX", '"BarLength" / 2')
    check(
        "pin station start on left end",
        adapter.add_sketch_constraint(
            f"{pin_station_line}.start", f"{left_legs[0]}.start", "vertical_points"
        ),
    )
    check(
        "pin station start on top face",
        adapter.add_sketch_constraint(
            f"{pin_station_line}.start", f"{left_rise}.start", "horizontal_points"
        ),
    )
    check(
        "clamp chain on the row",
        adapter.add_sketch_constraint(
            f"{right_legs[0]}.start", "origin", "horizontal_points"
        ),
    )
    dimension_between(
        adapter,
        f"{left_rise}.start",
        f"{left_rise}.end",
        "vertical_distance",
        BORE_ROW_FROM_TOP,
        "hanger and axle row from top",
    )
    row.record("BoreRowFromTop", '"BarTop"')
    dimension_between(
        adapter,
        f"{right_rise}.start",
        f"{right_rise}.end",
        "vertical_distance",
        BORE_ROW_FROM_TOP,
        "clamp row from top",
    )
    row.record("ClampRowFromTop", '"BarTop"')
    start = f"{left_legs[0]}.start"
    for a, b, span, name, drive in (
        (start, f"{left_legs[0]}.end", HANGER_SCREW_STATIONS[0], "HangerStation1", '"HangerStation1"'),
        (start, f"{left_legs[1]}.end", HANGER_SCREW_STATIONS[1], "HangerStation2", '"HangerStation2"'),
        (f"{pin_station_line}.start", f"{pin_station_line}.end", HANGER_PIN_STATION, "HangerPinStation", '"HangerPinStation"'),
        (start, f"{left_legs[2]}.end", AXLE_BORE_STATION, "RowAxleStation", '"AxleBoreStation"'),
        (start, f"{right_legs[0]}.start", CLAMP_STATIONS[0], "ClampStation1", '"ClampStation1"'),
        (start, f"{right_legs[0]}.end", CLAMP_STATIONS[1], "ClampStation2", '"ClampStation2"'),
    ):
        dimension_between(adapter, a, b, "horizontal_distance", span, name)
        row.record(name, drive)
    for drop_line, span, name, drive in (
        (pin_drop1, HANGER_PIN_DROPS[0], "HangerPinTopDrop1", '"HangerPinTopDrop1"'),
        (pin_drop2, HANGER_PIN_DROPS[1], "HangerPinTopDrop2", '"HangerPinTopDrop2"'),
    ):
        dimension_between(
            adapter, f"{drop_line}.start", f"{drop_line}.end", "vertical_distance", span, name
        )
        row.record(name, drive)
    ensure_fully_defined(adapter, "bore row sketch")
    check("exit_sketch bore row", adapter.exit_sketch())
    name_last_feature(adapter, "BoreRowReference")
    return row.apply(adapter, "BoreRowReference")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    set_global(adapter, "BarSide", f"{BAR_SIDE}mm")
    set_global(adapter, "BarTop", f"{BAR_TOP_ABOVE_ROW}mm")
    set_global(adapter, "BarDepth", f"{BAR_DEPTH}mm")
    set_global(adapter, "BarLength", f"{BAR_LENGTH}mm")
    set_global(adapter, "HangerStation1", f"{HANGER_SCREW_STATIONS[0]}mm")
    set_global(adapter, "HangerStation2", f"{HANGER_SCREW_STATIONS[1]}mm")
    set_global(adapter, "HangerPinStation", f"{HANGER_PIN_STATION}mm")
    set_global(adapter, "HangerPinTopDrop1", f"{HANGER_PIN_DROPS[0]}mm")
    set_global(adapter, "HangerPinTopDrop2", f"{HANGER_PIN_DROPS[1]}mm")
    set_global(adapter, "ClampStation1", f"{CLAMP_STATIONS[0]}mm")
    set_global(adapter, "ClampStation2", f"{CLAMP_STATIONS[1]}mm")
    set_global(adapter, "AxleBoreDia", f"{AXLE_BORE_DIA}mm")
    set_global(adapter, "AxleBoreStation", f"{AXLE_BORE_STATION}mm")

    drive_jobs: list[tuple[str, str]] = []

    bar = SketchDims()
    check("create_sketch bar", adapter.create_sketch("Front"))
    bottom_y = BAR_TOP_ABOVE_ROW - BAR_SIDE
    edges = add_line_chain(
        adapter,
        [
            (LEFT_END_X, bottom_y),
            (-LEFT_END_X, bottom_y),
            (-LEFT_END_X, BAR_TOP_ABOVE_ROW),
            (LEFT_END_X, BAR_TOP_ABOVE_ROW),
        ],
    )
    for edge, direction in zip(
        edges, ("horizontal", "vertical", "horizontal", "vertical"), strict=True
    ):
        check(
            f"bar {direction} {edge}",
            adapter.add_sketch_constraint(edge, None, direction),
        )
    dimension_between(
        adapter,
        f"{edges[0]}.start",
        f"{edges[0]}.end",
        "horizontal_distance",
        BAR_LENGTH,
        "bar length",
    )
    bar.record("Length", '"BarLength"')
    dimension_between(
        adapter,
        f"{edges[1]}.start",
        f"{edges[1]}.end",
        "vertical_distance",
        BAR_SIDE,
        "bar height",
    )
    bar.record("Side", '"BarSide"')
    anchor_point_to_origin(
        adapter, f"{edges[1]}.end", -LEFT_END_X, BAR_TOP_ABOVE_ROW, "bar top right"
    )
    bar.record("BarEndX", '"BarLength" / 2')
    bar.record("BarTopY", '"BarTop"')
    ensure_fully_defined(adapter, "bar sketch")
    check("exit_sketch bar", adapter.exit_sketch())
    name_last_feature(adapter, "BarProfile")
    drive_jobs += bar.apply(adapter, "BarProfile")
    check(
        "extrude bar",
        adapter.create_extrusion(
            ExtrusionParameters(depth=BAR_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Bar")
    bar_depth = name_dimensions(adapter, "Bar", ["BarDepth"])
    drive_jobs.append((bar_depth[0], '"BarDepth"'))

    expected = BAR_LENGTH * BAR_SIDE * BAR_DEPTH
    volume_check(adapter, "bar", expected, 0.005 * expected)

    # All bores enter from the bar FRONT face (local z = -BAR_DEPTH/2, the
    # pen-hanger and clamp-screw head side):
    # * 2x #4-40 UNC-2B THRU tapped pen-hanger holes (HangerTaps)
    # * 2x #8 normal-clearance clamp-screw through holes (ClampHoles)
    # * 2x 1/16 x .25 blind alignment pin holes (HangerPinHoles)
    # * 1x 3/16 drilled through axle bore (AxleBore)
    front_z = -BAR_DEPTH / 2.0
    tap_dia = blind_cut_dia_mm(HANGER_TAP_SPEC)
    clamp_dia = blind_cut_dia_mm(CLAMP_HOLE_SPEC)
    tap_cut = wizard_holes(
        adapter,
        HANGER_TAP_SPEC,
        [[x, 0.0, front_z] for x in HANGER_SCREW_X],
        (0.0, 0.0, -1.0),
        "pen-hanger tapped holes (#4-40 UNC THRU)",
        name="HangerTaps",
        expect_dia_mm=HANGER_TAP_DRILL_DIA,
        placement_dims=[
            (("HangerTap1Cx", '"BarLength" / 2 - "HangerStation1"'), (None, None)),
            (
                ("HangerTap2Cx", '"BarLength" / 2 - "HangerStation2"'),
                (None, None),
            ),
        ],
    )
    drive_jobs += tap_cut.placement_drive_jobs
    expected -= len(HANGER_SCREW_X) * math.pi * (tap_dia / 2.0) ** 2 * BAR_DEPTH
    volume_check(adapter, "bar with hanger taps", expected, 1.0)

    clamp_cut = wizard_holes(
        adapter,
        CLAMP_HOLE_SPEC,
        [[x, 0.0, front_z] for x in CLAMP_HOLE_X],
        (0.0, 0.0, -1.0),
        "clamp-screw clearance holes (#8)",
        name="ClampHoles",
        expect_dia_mm=CLAMP_HOLE_DIA,
        placement_dims=[
            (("ClampHole1Cx", '"ClampStation1" - "BarLength" / 2'), (None, None)),
            (("ClampHole2Cx", '"ClampStation2" - "BarLength" / 2'), (None, None)),
        ],
    )
    drive_jobs += clamp_cut.placement_drive_jobs
    expected -= 2.0 * math.pi * (clamp_dia / 2.0) ** 2 * BAR_DEPTH
    volume_check(adapter, "bar with clamp holes", expected, 1.0)

    # 2x 1/16 x .25 native Hole Wizard blind alignment pin holes from bar front.
    pin_cut = wizard_holes(
        adapter,
        HANGER_PIN_SPEC,
        [[HANGER_PIN_X, y, front_z] for y in HANGER_PIN_YS],
        (0.0, 0.0, -1.0),
        "pen-hanger alignment pin holes (1/16 blind)",
        name="HangerPinHoles",
        expect_dia_mm=HANGER_PIN_HOLE_DIA,
        placement_dims=[
            (
                ("HangerPin1Cx", '"BarLength" / 2 - "HangerPinStation"'),
                ("HangerPin1Cy", '"BarTop" - "HangerPinTopDrop1"'),
            ),
            (
                SharedCoordinate(0),
                ("HangerPin2Cy", '"HangerPinTopDrop2" - "BarTop"'),
            ),
        ],
    )
    drive_jobs += pin_cut.placement_drive_jobs
    v_pins = len(HANGER_PIN_YS) * blind_hole_volume_mm3(
        HANGER_PIN_HOLE_DIA, HANGER_PIN_HOLE_DEPTH
    )
    expected -= v_pins
    volume_check(adapter, "bar with hanger pin holes", expected, max(0.5, 0.05 * v_pins))

    # Drilled 3/16 axle bore, through along Z.
    bore = SketchDims()
    check("create_sketch axle bore", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    try:
        bore_circle = check(
            "axle bore circle",
            adapter.add_circle(AXLE_BORE_X, 0.0, AXLE_BORE_DIA / 2.0),
        )
        station_line = check(
            "axle bore station line",
            adapter.add_line(-BAR_LENGTH / 2.0, 0.0, AXLE_BORE_X, 0.0),
        )
    finally:
        set_sketch_direct_db(adapter, False)
    segment = _early_bound(adapter._sketch_entities[station_line], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError("axle bore station line did not take construction flag")
    check(
        "axle bore station line on the centre",
        adapter.add_sketch_constraint(
            f"{station_line}.end", f"{bore_circle}.center", "coincident"
        ),
    )
    check(
        "axle bore station line horizontal",
        adapter.add_sketch_constraint(station_line, None, "horizontal"),
    )
    anchor_point_to_origin(
        adapter, f"{station_line}.start", -BAR_LENGTH / 2.0, 0.0, "bar left end"
    )
    bore.record("AxleBoreEndX", '"BarLength" / 2')
    dimension_between(
        adapter,
        f"{station_line}.start",
        f"{station_line}.end",
        "horizontal_distance",
        AXLE_BORE_STATION,
        "axle bore station",
    )
    bore.record("AxleBoreStation", '"AxleBoreStation"')
    check(
        "axle bore diameter",
        adapter.add_sketch_dimension(
            bore_circle, None, "diameter", AXLE_BORE_DIA
        ),
    )
    bore.record("AxleBoreDia", '"AxleBoreDia"')
    ensure_fully_defined(adapter, "axle bore sketch")
    check("exit_sketch axle bore", adapter.exit_sketch())
    name_last_feature(adapter, "AxleBoreProfile")
    drive_jobs += bore.apply(adapter, "AxleBoreProfile")
    check(
        "cut axle bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.0 * BAR_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "AxleBore")
    expected -= math.pi * (AXLE_BORE_DIA / 2.0) ** 2 * BAR_DEPTH
    volume_check(adapter, "bar with axle bore", expected, 1.0)

    drive_jobs += _author_bore_row(adapter)

    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(adapter, "driven wheel bar (equations neutral)", expected, 1.0)

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)

    _axle_bore_limits(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_dimension_callouts(adapter)
    blank_sketch(adapter, "BoreRowReference")
    row_feature = _early_bound(
        _early_bound(adapter.currentModel, "IPartDoc").FeatureByName(
            "BoreRowReference"
        ),
        "IFeature",
    )
    if int(row_feature.Visible) != 1:  # swVisibilityStateHide
        raise RuntimeError("BoreRowReference still visible after BlankSketch")
    apply_drawing_properties(
        adapter, PART_NAME, {"Isometric View Note": ISOMETRIC_VIEW_NOTE}
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

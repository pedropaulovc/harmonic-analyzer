r"""Build crank arm MHA-DT-06 for the separate through-hub construction.

The arm is a plain 5/16-in bar with a match-fitted MHA-DT-31 seat.  It no
longer mounts directly on the crankshaft and no longer carries the MHA-DT-09
cross-hole.  A blind axial seam groove enters the outboard face at six o'clock,
parallel to the shaft, and accepts MHA-DT-VN-59 for half the arm thickness.  The
outboard witness is a small punched representation, not a machined dimple.
The seat's inboard mouth carries the .010 X 45° chamfer that clears the
MHA-DT-31 shoulder root (dt_crank_arm_hub_seat_spec).

Layout: arm length +X, width +/-Y, thickness +Z.  In the drive train
local +X hangs down and local +Z faces outboard.

Run with SolidWorks open::

    uv run python cad\scripts\build_dt_crank_arm.py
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
from _feature_tree import name_last_feature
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
from _features import lens_area
from _hole_spec import blind_cut_dia_mm
from _holes import wizard_holes

import _telemetry
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _part_pmi import author_part_pmi
from _visibility import blank_reference_geometry
from dt_crank_arm_hub_seat_spec import ARM_SEAT_CHAMFER
from dt_crank_arm_spec import (
    ANCHOR_SCREW_X,
    ANCHOR_SCREW_Y,
    ANCHOR_HOLE_SPEC,
    ARM_C2C,
    ARM_THICKNESS,
    ARM_WIDTH,
    AXIAL_PIN_DIA,
    AXIAL_PIN_X,
    AXIAL_PIN_Y,
    DRAWING_NOTES,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    FIDUCIAL_MODEL_DEPTH,
    FIDUCIAL_MODEL_DIA,
    FIDUCIAL_X,
    FIDUCIAL_Y,
    HALF_WIDTH,
    AXIS_FROM_EDGE_STATION_X,
    HANDLE_PIVOT_HOLE_SPEC,
    HUB_SEAT_DIA,
    ISOMETRIC_VIEW_NOTE,
    SEAM_DEPTH,
    SURFACE_FINISHES,
)
from crank_native_acceptance import assert_signed_circle_center

PART_NAME = "dt-crank-arm"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring


THROUGH_CUT_DEPTH = 40.0  # mid-plane total; > any extent it crosses


def _volume(adapter) -> float:
    res = adapter.get_mass_properties()
    return res.data.volume if res.is_success else float("nan")


def _as_construction(adapter, entity_id: str) -> None:
    """Flag a registered sketch line as construction geometry.

    ``ConstructionGeometry`` is declared on the base ISketchSegment, not the
    derived ISketchLine the entity registry binds -- rebind before the set.
    """
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import CreatePlaneParameters, ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations): every module constant above as a named
    # global that drives the dimensions below. The mm suffix is load-bearing --
    # this is an INCH document and the equation manager reads BARE numbers in
    # document units, so an unsuffixed 66 would be read as 66 inches and blow the
    # part up 25.4x. Both end radii are half the width, so the handle end stays
    # a semicircle about the pivot when either changes.
    set_global(adapter, "ArmC2C", f"{ARM_C2C}mm")
    set_global(adapter, "ArmWidth", f"{ARM_WIDTH}mm")
    set_global(adapter, "ArmThickness", f"{ARM_THICKNESS}mm")
    set_global(adapter, "HubSeatDia", f"{HUB_SEAT_DIA}mm")
    set_global(adapter, "AxialPinDia", f"{AXIAL_PIN_DIA}mm")
    set_global(adapter, "SeamDepth", f"{SEAM_DEPTH}mm")
    set_global(adapter, "FiducialDia", f"{FIDUCIAL_MODEL_DIA}mm")
    set_global(adapter, "HubSeatChamfer", f"{ARM_SEAT_CHAMFER}mm")
    set_global(adapter, "FiducialDepth", f"{FIDUCIAL_MODEL_DEPTH}mm")
    # Sketch distance dimensions are unsigned magnitudes; the negative seeded
    # X coordinate below retains the witness's intended quadrant.
    set_global(adapter, "FiducialX", f"{abs(FIDUCIAL_X)}mm")
    set_global(adapter, "FiducialY", f"{abs(FIDUCIAL_Y)}mm")
    set_global(adapter, "AnchorScrewX", f"{ANCHOR_SCREW_X}mm")
    set_global(adapter, "AnchorScrewY", f"{ANCHOR_SCREW_Y}mm")

    # Each sketch declares its dim names + drive equations as it is built; a
    # per-sketch SketchDims records each dim in emission order, then apply()
    # renames them and collects the drive jobs run in one deferred batch at the
    # end (every equation target must resolve against the finished model).
    drive_jobs: list[tuple[str, str]] = []

    # Arm outline: two full-radius end caps -- the boss about the origin, the
    # handle end about the pivot (ch11 p.14) -- joined by the two long edges.
    # Direct-to-DB so no inferred relation lands on the caps; the edges'
    # endpoints merge with the cap endpoints at creation (build_dt_pinion_bracket).
    outline = SketchDims()
    check("create_sketch outline", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    arc = check(
        "add_arc boss cap",
        adapter.add_arc(0.0, 0.0, 0.0, HALF_WIDTH, 0.0, -HALF_WIDTH),
    )
    bottom = check(
        "add bottom long edge",
        adapter.add_line(0.0, -HALF_WIDTH, ARM_C2C, -HALF_WIDTH),
    )
    end_cap = check(
        "add_arc handle-end cap",
        adapter.add_arc(ARM_C2C, 0.0, ARM_C2C, -HALF_WIDTH, ARM_C2C, HALF_WIDTH),
    )
    check(
        "add top long edge",
        adapter.add_line(ARM_C2C, HALF_WIDTH, 0.0, HALF_WIDTH),
    )
    set_sketch_direct_db(adapter, False)
    check("constraint horizontal bottom", adapter.add_sketch_constraint(bottom, None, "horizontal"))
    # Manual dims recorded into SketchDims as created (creation order): the
    # bottom edge's run to the pivot, the boss-cap radius, the end-cap radius.
    # The run duplicates the printed PivotStation, so it is never marked.
    check(
        f"dimension long-edge run = {ARM_C2C:g}",
        adapter.add_sketch_dimension(bottom, None, "linear", ARM_C2C),
    )
    outline.record("EdgeRun", '"ArmC2C"')
    # Boss cap: centre at the origin + radius + both ends on the Y axis
    # fully pin the semicircle.
    check(
        "boss centre -> origin",
        adapter.add_sketch_constraint(f"{arc}.center", "origin", "coincident"),
    )
    check("boss radius", adapter.add_sketch_dimension(arc, None, "radial", HALF_WIDTH))
    outline.record("BossRadius", '"ArmWidth" / 2')
    for point in (f"{arc}.start", f"{arc}.end"):
        check(
            f"{point} on Y axis",
            adapter.add_sketch_constraint(point, "origin", "vertical_points"),
        )
    # Handle-end cap: its start rides the bottom edge's end, both ends stand
    # plumb over its centre, and its radius closes it.  The top edge needs no
    # relation of its own: both of its merged ends are already pinned, so a
    # horizontal there would be redundant.
    check("end cap radius", adapter.add_sketch_dimension(end_cap, None, "radial", HALF_WIDTH))
    outline.record("EndRadius", '"ArmWidth" / 2')
    for end in ("start", "end"):
        check(
            f"end cap {end} plumb over its centre",
            adapter.add_sketch_constraint(
                f"{end_cap}.{end}", f"{end_cap}.center", "vertical_points"
            ),
        )
    ensure_fully_defined(adapter, "arm outline")
    check("exit_sketch outline", adapter.exit_sketch())
    name_last_feature(adapter, "ArmOutline")
    drive_jobs += outline.apply(adapter, "ArmOutline")
    check(
        "extrude arm",
        adapter.create_extrusion(ExtrusionParameters(depth=ARM_THICKNESS)),
    )
    name_last_feature(adapter, "Arm")
    depth_dim = name_dimensions(adapter, "Arm", ["Depth"])
    drive_jobs += [(depth_dim[0], '"ArmThickness"')]
    vol = _volume(adapter)
    _telemetry.info(f"volume after extrude: {vol:.1f} mm^3")

    # Match-fitted through-hub seat.  The assigned actual MHA-DT-31 is lightly
    # arbor-pressed into this nominal bore until its shoulder meets the arm's
    # inboard face; no independent numeric fit band competes with that process.
    hub_seat = SketchDims()
    check("create_sketch hub seat", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        HUB_SEAT_DIA / 2.0,
        "hub seat",
        dims=hub_seat,
        names=("HubSeatX", "HubSeatY", "HubSeatDia"),
        drives=(None, None, '"HubSeatDia"'),
    )
    ensure_fully_defined(adapter, "hub seat sketch")
    check("exit_sketch hub seat", adapter.exit_sketch())
    name_last_feature(adapter, "HubSeatProfile")
    drive_jobs += hub_seat.apply(adapter, "HubSeatProfile")
    check(
        "cut hub seat",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=THROUGH_CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "HubSeat")
    # The inboard mouth (z = 0, the face that bears on the MHA-DT-31
    # shoulder): a 45-degree chamfer whose least leg clears the shoulder's
    # root.  The outboard mouth stands flush with the hub's front face and
    # seats nothing, so it keeps the title block's edge break.  The seam
    # groove enters from the outboard face and stops short of z = 0.
    vol = _volume(adapter)
    check(
        "chamfer hub seat inboard mouth",
        adapter.add_chamfer(ARM_SEAT_CHAMFER, [[-HUB_SEAT_DIA / 2.0, 0.0, 0.0]]),
    )
    name_last_feature(adapter, "HubSeatChamfer")
    chamfer_dim = name_dimensions(adapter, "HubSeatChamfer", ["HubSeatChamferSize"])
    drive_jobs += [(chamfer_dim[0], '"HubSeatChamfer"')]
    # A ring of right-triangle section, legs c, its centroid c/3 out from the
    # bore wall (Pappus).
    v_chamfer = (
        math.pi * ARM_SEAT_CHAMFER**2 * (HUB_SEAT_DIA / 2.0 + ARM_SEAT_CHAMFER / 3.0)
    )
    volume_check(
        adapter, "hub seat mouth chamfer", vol - v_chamfer, 0.05 * v_chamfer
    )

    # Handle-pivot native fractional-drill hole at the handle-pivot centre,
    # drilled +Z through the plate while the body is still prismatic.
    pivot_cut = wizard_holes(
        adapter,
        HANDLE_PIVOT_HOLE_SPEC,
        [[ARM_C2C, 0.0, ARM_THICKNESS]],
        (0.0, 0.0, 1.0),
        f"handle-pivot hole ({HANDLE_PIVOT_HOLE_SPEC.size})",
        name="PivotBore",
        expect_dia_mm=blind_cut_dia_mm(HANDLE_PIVOT_HOLE_SPEC),
        placement_dims=[(("PivotBoreX", '"ArmC2C"'), (None, None))],
    )
    drive_jobs += pivot_cut.placement_drive_jobs
    vol = _volume(adapter)
    _telemetry.info(f"volume after bores: {vol:.1f} mm^3")

    # HandleSeat is the arm's outboard/operator face after placement.
    check(
        f"create_plane HandleSeat (Front Plane, +{ARM_THICKNESS})",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Front Plane", offset=ARM_THICKNESS
            )
        ),
    )
    name_last_feature(adapter, "HandleSeat")

    # Small visual punch witness.  The drawing prints its two ordinates from
    # the hub-seat axis (FiducialX/FiducialY, marked below); its diameter and
    # depth are only a restrained representation and never print.
    fiducial = SketchDims()
    check("create_sketch arm fiducial", adapter.create_sketch("HandleSeat"))
    define_circle(
        adapter,
        FIDUCIAL_X,
        FIDUCIAL_Y,
        FIDUCIAL_MODEL_DIA / 2.0,
        "arm punch witness",
        dims=fiducial,
        names=("FiducialX", "FiducialY", "FiducialDia"),
        drives=('"FiducialX"', '"FiducialY"', '"FiducialDia"'),
    )
    ensure_fully_defined(adapter, "arm fiducial sketch")
    check("exit_sketch arm fiducial", adapter.exit_sketch())
    name_last_feature(adapter, "FiducialProfile")
    drive_jobs += fiducial.apply(adapter, "FiducialProfile")
    check(
        "cut arm fiducial",
        adapter.create_cut_extrude(
            ExtrusionParameters(
                depth=2.0 * FIDUCIAL_MODEL_DEPTH,
                both_directions=True,
            )
        ),
    )
    name_last_feature(adapter, "PunchedFiducial")
    # Hidden but still selectable by name for the handle-collar mate.
    blank_reference_geometry(adapter, (("HandleSeat", "PLANE"),))
    vol = _volume(adapter)
    _telemetry.info(f"volume after punch witness: {vol:.1f} mm^3")

    # Keeper-chain anchor: a #2-56 tap through the arm (ch11 p.14; owner
    # ruling 2026-11-08), .11 from the +Y edge; the MHA-DT-VN-70 binding-head
    # screw clamps the jack chain's end link through its eye.
    anchor_cut = wizard_holes(
        adapter,
        ANCHOR_HOLE_SPEC,
        [[ANCHOR_SCREW_X, ANCHOR_SCREW_Y, ARM_THICKNESS]],
        (0.0, 0.0, 1.0),
        f"keeper-chain anchor tap ({ANCHOR_HOLE_SPEC.size})",
        name="AnchorTap",
        placement_dims=[(("AnchorX", '"AnchorScrewX"'), ("AnchorY", '"AnchorScrewY"'))],
    )
    drive_jobs += anchor_cut.placement_drive_jobs
    vol = _volume(adapter)
    _telemetry.info(f"volume after anchor tap: {vol:.1f} mm^3")

    # MHA-DT-VN-59 axial seam groove: a blind cylinder from the outboard face,
    # centred exactly on the nominal MHA-DT-31 seat at six o'clock (toward the
    # hanging handle).  The cut leaves only its arm-side segment here; the
    # complementary segment is match-drilled in the assembled hub.
    before_axial_groove = _volume(adapter)
    axial_groove = SketchDims()
    check("create_sketch axial seam groove", adapter.create_sketch("HandleSeat"))
    define_circle(
        adapter,
        AXIAL_PIN_X,
        AXIAL_PIN_Y,
        AXIAL_PIN_DIA / 2.0,
        "axial seam groove",
        dims=axial_groove,
        names=("AxialPinX", "AxialPinY", "AxialPinDia"),
        drives=('"HubSeatDia" / 2', None, '"AxialPinDia"'),
    )
    ensure_fully_defined(adapter, "axial seam groove sketch")
    check("exit_sketch axial seam groove", adapter.exit_sketch())
    name_last_feature(adapter, "AxialPinGrooveProfile")
    drive_jobs += axial_groove.apply(adapter, "AxialPinGrooveProfile")
    check(
        "cut axial seam groove",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=SEAM_DEPTH)
        ),
    )
    name_last_feature(adapter, "AxialPinGroove")
    # The cut depth follows the SeamDepth global the hub prints (Codjiflo
    # review of 278bcf933: an unbound cut could diverge from the print).
    groove_depth = name_dimensions(adapter, "AxialPinGroove", ["GrooveDepth"])
    drive_jobs += [(groove_depth[0], '"SeamDepth"')]
    vol = _volume(adapter)
    expected_arm_groove = (
        math.pi * (AXIAL_PIN_DIA / 2.0) ** 2
        - lens_area(AXIAL_PIN_DIA / 2.0, HUB_SEAT_DIA / 2.0)
    ) * SEAM_DEPTH
    if abs((before_axial_groove - vol) - expected_arm_groove) > max(
        0.5, 0.02 * expected_arm_groove
    ):
        raise RuntimeError(
            "arm axial seam groove removed "
            f"{before_axial_groove - vol:.2f} mm^3, expected {expected_arm_groove:.2f}"
        )

    # REFERENCE sketches (drawing-simplicity-policy.md `How the repository implements the guidelines`): the sheet prints the pivot and anchor
    # stations from the hub-seat axis, the anchor's offset from the top long
    # edge and the stock width, yet no feature dimension carries any of them --
    # the Hole Wizard placement sketches measure from the origin and the
    # outline is driven by its half-width and tangent constraints.
    # Each reference's driving dimension is the displayed value.  They remain
    # construction geometry rather than blanked sketches: blanked dimensions do
    # not reach InsertModelAnnotations3, while hiding a drawing-view sketch also
    # hides its imported dimensions.  Construction lines can print grey, so all
    # of them lie under the arm axis, an edge, or a centre-mark line.  The
    # anchor station runs along the axis rather than diagonally to the tap.
    # Direct-to-DB avoids creation-time inference duplicating the explicit
    # relations below and over-defining the sketch.
    stations = SketchDims()
    check("create_sketch station reference", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    pivot_ref = check(
        "pivot station reference line",
        adapter.add_line(0.0, 0.0, ARM_C2C, 0.0),
    )
    anchor_ref = check(
        "anchor station reference line",
        adapter.add_line(0.0, 0.0, ANCHOR_SCREW_X, 0.0),
    )
    offset_ref = check(
        "anchor offset reference line",
        adapter.add_line(
            ANCHOR_SCREW_X, HALF_WIDTH, ANCHOR_SCREW_X, ANCHOR_SCREW_Y
        ),
    )
    # The width reads across the pivot's vertical centre-mark line: the
    # rounded end has no straight edge left to carry it.
    width_ref = check(
        "arm width reference line",
        adapter.add_line(ARM_C2C, -HALF_WIDTH, ARM_C2C, HALF_WIDTH),
    )
    set_sketch_direct_db(adapter, False)
    for line in (pivot_ref, anchor_ref, offset_ref, width_ref):
        _as_construction(adapter, line)
    for line, label in ((pivot_ref, "pivot"), (anchor_ref, "anchor")):
        check(
            f"{label} station reference horizontal",
            adapter.add_sketch_constraint(line, None, "horizontal"),
        )
    for line, label in ((pivot_ref, "pivot"), (anchor_ref, "anchor")):
        check(
            f"{label} station reference starts on the bore axis",
            adapter.add_sketch_constraint(
                f"{line}.start", "origin", "coincident"
            ),
        )
    check(
        "anchor offset reference vertical",
        adapter.add_sketch_constraint(offset_ref, None, "vertical"),
    )
    check(
        "anchor offset reference ends above the anchor station",
        adapter.add_sketch_constraint(
            f"{offset_ref}.end", f"{anchor_ref}.end", "vertical_points"
        ),
    )
    check(
        "arm width reference vertical",
        adapter.add_sketch_constraint(width_ref, None, "vertical"),
    )
    # Dimensions in creation order; SketchDims renames them by that order.
    dimension_between(
        adapter,
        f"{pivot_ref}.start",
        f"{pivot_ref}.end",
        "horizontal_distance",
        ARM_C2C,
        "pivot station reference",
    )
    stations.record("PivotStation", '"ArmC2C"')
    dimension_between(
        adapter,
        f"{anchor_ref}.start",
        f"{anchor_ref}.end",
        "horizontal_distance",
        ANCHOR_SCREW_X,
        "anchor station reference",
    )
    stations.record("AnchorStation", '"AnchorScrewX"')
    dimension_between(
        adapter,
        f"{anchor_ref}.end",
        f"{offset_ref}.end",
        "vertical_distance",
        ANCHOR_SCREW_Y,
        "anchor axis height reference",
    )
    stations.record("AnchorY", '"AnchorScrewY"')
    dimension_between(
        adapter,
        f"{offset_ref}.start",
        f"{offset_ref}.end",
        "vertical_distance",
        HALF_WIDTH - ANCHOR_SCREW_Y,
        "anchor offset reference",
    )
    stations.record("AnchorOffset", '"ArmWidth" / 2 - "AnchorScrewY"')
    dimension_between(
        adapter,
        f"{width_ref}.start",
        f"{width_ref}.end",
        "vertical_distance",
        ARM_WIDTH,
        "arm width reference",
    )
    stations.record("Width", '"ArmWidth"')
    anchor_point_to_origin(
        adapter, f"{width_ref}.start", ARM_C2C, -HALF_WIDTH, "arm width reference"
    )
    stations.record("WidthX", '"ArmC2C"')
    stations.record("WidthY", '"ArmWidth" / 2')
    # The bore/pivot axis from the top long edge (dt_crank_arm_spec
    # AXIS_FROM_EDGE_*): a vertical construction line from the axis up to the
    # edge's height, its foot on the axis at its station.
    set_sketch_direct_db(adapter, True)
    edge_ref = check(
        "axis-from-edge reference line",
        adapter.add_line(
            AXIS_FROM_EDGE_STATION_X, 0.0, AXIS_FROM_EDGE_STATION_X, HALF_WIDTH
        ),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, edge_ref)
    check(
        "axis-from-edge reference vertical",
        adapter.add_sketch_constraint(edge_ref, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter, f"{edge_ref}.start", AXIS_FROM_EDGE_STATION_X, 0.0, "axis-from-edge foot"
    )
    stations.record("AxisFromEdgeX")
    dimension_between(
        adapter,
        f"{edge_ref}.start",
        f"{edge_ref}.end",
        "vertical_distance",
        HALF_WIDTH,
        "axis-from-edge reference",
    )
    stations.record("AxisFromEdge", '"ArmWidth" / 2')
    ensure_fully_defined(adapter, "station reference sketch")
    check("exit_sketch station reference", adapter.exit_sketch())
    name_last_feature(adapter, "StationReference")
    drive_jobs += stations.apply(adapter, "StationReference")


    # Named axes for semantic assembly mates.  Axis1 is the through-hub seat,
    # Axis2 the handle pivot, Axis3 the six-o'clock axial MHA-DT-VN-59 seam.
    name_bore_axis(adapter, "Top Plane", 0.0, "Right Plane", 0.0, "hub seat axis")
    pivot_axis = name_bore_axis(
        adapter,
        "Top Plane",
        0.0,
        "Right Plane",
        ARM_C2C,
        "pivot bore axis",
        drive_b='"ArmC2C"',
        drive_jobs=drive_jobs,
    )
    seam_axis = name_bore_axis(
        adapter,
        "Top Plane",
        0.0,
        "Right Plane",
        AXIAL_PIN_X,
        "axial seam pin axis",
        drive_b='"HubSeatDia" / 2',
        drive_jobs=drive_jobs,
    )
    _telemetry.info(
        f"handle pivot -> {pivot_axis} (Axis2); axial seam -> {seam_axis} (Axis3)"
    )

    # Apply the deferred drive equations now -- after the whole model + a rebuild
    # exists, so every target resolves. Each equation evaluates to the value just
    # built, so the geometry must not move; the as-built volume captured above is
    # the neutrality reference for the re-check below.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    assert_signed_circle_center(
        adapter,
        "AxialPinGrooveProfile",
        label="MHA-DT-06 six-o'clock seam",
        expected_sketch_xy_mm=(AXIAL_PIN_X, AXIAL_PIN_Y),
        expected_model_xyz_mm=(AXIAL_PIN_X, AXIAL_PIN_Y, ARM_THICKNESS),
        axis_name=seam_axis,
        axis_expected_components_mm={0: AXIAL_PIN_X, 1: AXIAL_PIN_Y},
    )
    assert_signed_circle_center(
        adapter,
        "FiducialProfile",
        label="MHA-DT-06 punched fiducial",
        expected_sketch_xy_mm=(FIDUCIAL_X, FIDUCIAL_Y),
        expected_model_xyz_mm=(FIDUCIAL_X, FIDUCIAL_Y, ARM_THICKNESS),
    )
    # The assigned actual hub governs the final match-fit bore; no independent
    # local band is authored on MHA-DT-06.
    volume_check(adapter, "driven crank arm (equations neutral)", vol, 0.001 * vol)

    # HandleSeat datum: the plate face OPPOSITE the origin plane (z =
    # ARM_THICKNESS). The chirality-mirrored drive-train maps part +z to
    # machine -z, so this is the arm's SOUTH face -- the crank handle's brass
    # collar butts flush against it (its Right/origin plane mates COINCIDENT
    # here, the flip-free seat idiom; seating on Front@arm instead buried the
    # collar inside the plate, 502 mm^3, 2026-07-05).


    # Manufacturing drawing support: mark exactly the print's dimensions (the
    # drawing recipe imports the marked set and must find every one of these),
    # author their decimal places on the part (drawing-simplicity-policy.md `How the repository implements the guidelines`: the places are
    # the tolerance, so the sheet reads them back instead of rewriting them),
    # and stamp the make-critical title-block properties.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    # The reference sketch owns printed dimensions but no geometry: hide it so
    # no assembly instance renders it (#880).  The drawing shows it per view
    # through _drawing_hidden_sketches to import those dimensions.
    blank_sketch(adapter, "StationReference")
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

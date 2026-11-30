r"""Reproduction script: pen hanger (book ch. 24, pp. 60-63; engineerguy 4/4
9:15-10:34; owner ruling 2026-11-29).

The black tapered steel strap mounted to the wheel support bar that guides the
pen rod: a 1/8 x 1-1/2 1018 CF flat strap tapering .76 -> .48 wide, lying on
the bar's front face and running 6.38 down from the bar top to above the
platen, with ONE single bent U-shaped .063 C260 brass sheet-metal guide
bracket (R.06 inside 90 deg bends, .48 wide, .97 reach, 1.69 outer span)
bonded face-to-face onto the strap's front face (Loctite 638).  Both slots
((.201) REF, .42 deep, 2X R.08 MAX corners) are cut in line through the upper
and lower flanges after the 24 h cure so the square pen rod hangs on its wire
inside both slots and lifts straight out of them.  The top end mounts to
MHA-MG-08 with 2x front-driven MHA-SH-VN-52 (#4-40 x 3/8 fillister screws)
through 2x #4 free-fit (#29) clearance holes (.179/.579 baseline) and 2x vertically
stacked MHA-PN-08 (1/16 x .37 drill-rod alignment pins) through 2x #52 holes
match-drilled at assembly.

Layout: origin at the strap's top edge on the rod line's x, on the bar's front
face (machine ``HANGER_POS``; all geometry lives in ``pn_pen_hanger_spec``).
The part is authored MACHINE-handed and placed IDENTITY, so local axes are
machine axes: the strap occupies y -162.052..0, z -3.175..0 (mm); the rod axis
is local (0, ., ROD_AXIS_Z).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pn_pen_hanger.py
"""

from __future__ import annotations

import math
import sys

from _appearance import BAR_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _document_units import apply_package_model_units
from _dimensions import drive_dimension, name_dimensions, set_global
from _feature_tree import name_last_feature
from _named_views import name_octant_views, octant_key
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _part_properties import part_drawing_unit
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
from _sketch_chains import define_polygon_chain
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _drawing_prefix import set_dimension_prefix
from _holes import wizard_holes
from _single_limit_tolerance import set_single_limit
from pn_pen_hanger_spec import (
    ARM_WIDTH,
    DIMENSION_PREFIXES,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    GUIDE_BEND_R_IN,
    GUIDE_BEND_R_OUT,
    GUIDE_FLAT_FLANGE_LEN,
    GUIDE_PLATE_WIDTH,
    GUIDE_SHEET_T,
    GUIDE_WEB_FLAT_LEN,
    ISOMETRIC_OCTANT,
    ISOMETRIC_VIEW_NOTE,
    PIN_DROPS,
    PIN_FROM_PLUS_X_CORNER,
    PIN_HOLE_DIA,
    PIN_HOLES_XY,
    PIN_X,
    PLATE_FRONT_Z,
    PLATE_REACH,
    SCREW_FROM_PLUS_X_CORNER,
    SCREW_HOLE_DIA,
    SCREW_HOLE_SPEC,
    SCREW_HOLES_XY,
    SCREW_Y,
    SLOT_BOTTOM,
    SLOT_BOTTOM_Z,
    SLOT_CORNER_R,
    SLOT_CORNER_R_BAND,
    SLOT_CORNER_R_TOL_TYPE,
    SLOT_DEPTH,
    SLOT_WIDTH,
    STRAP_BOT_X,
    STRAP_BOT_Y,
    STRAP_OUTLINE,
    STRAP_RISE,
    STRAP_T,
    STRAP_TOP_WIDTH,
    STRAP_TOP_X,
    STRAP_Z,
    UPPER_PLATE_DROP,
)

PART_NAME = "pn-pen-hanger"
MATERIAL = "Plain Carbon Steel"  # black hardware (strap 1018 CF + brass U-guide)
_SLOT_OVERCUT_MM = 2.0


def _as_construction(adapter, entity_id: str) -> None:
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _build_u_guide(adapter) -> list[tuple[str, str]]:
    """One-piece bent U-guide bracket on the Right plane ((u, v) = (-z, y)),
    extruded mid-plane along X by GUIDE_PLATE_WIDTH and merged with the strap.

    All four quarter-circle arcs are created counter-clockwise (adapter.add_arc
    convention): upper outer/inner run 90 -> 180 deg, lower outer/inner run
    180 -> 270 deg.  Concentric + tangent + equal + collinear constraints reduce
    the 12-segment profile to exactly 6 driving dimensions (UWebBack,
    UpperPlateDrop, UGuideFootY, PlateReach, PlateThick, GuideBendRIn).
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    u_web_out = STRAP_T
    u_web_in = STRAP_T + GUIDE_SHEET_T
    u_bend_c = STRAP_T + GUIDE_BEND_R_OUT
    u_front = STRAP_T + PLATE_REACH

    v_up_out = -UPPER_PLATE_DROP
    v_up_in = -(UPPER_PLATE_DROP + GUIDE_SHEET_T)
    v_up_c = -(UPPER_PLATE_DROP + GUIDE_BEND_R_OUT)
    v_lo_c = STRAP_BOT_Y + GUIDE_BEND_R_OUT
    v_lo_in = STRAP_BOT_Y + GUIDE_SHEET_T
    v_lo_out = STRAP_BOT_Y

    sketch = SketchDims()
    check("create_sketch U-guide", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    up_out = check("u_up_out", adapter.add_line(u_front, v_up_out, u_bend_c, v_up_out))
    arc_up_out = check(
        "u_arc_up_out",
        adapter.add_arc(u_bend_c, v_up_c, u_bend_c, v_up_out, u_web_out, v_up_c),
    )
    web_out = check(
        "u_web_out", adapter.add_line(u_web_out, v_up_c, u_web_out, v_lo_c)
    )
    arc_lo_out = check(
        "u_arc_lo_out",
        adapter.add_arc(u_bend_c, v_lo_c, u_web_out, v_lo_c, u_bend_c, v_lo_out),
    )
    lo_out = check("u_lo_out", adapter.add_line(u_bend_c, v_lo_out, u_front, v_lo_out))
    lo_end = check("u_lo_end", adapter.add_line(u_front, v_lo_out, u_front, v_lo_in))
    lo_in = check("u_lo_in", adapter.add_line(u_front, v_lo_in, u_bend_c, v_lo_in))
    arc_lo_in = check(
        "u_arc_lo_in",
        adapter.add_arc(u_bend_c, v_lo_c, u_web_in, v_lo_c, u_bend_c, v_lo_in),
    )
    web_in = check("u_web_in", adapter.add_line(u_web_in, v_lo_c, u_web_in, v_up_c))
    arc_up_in = check(
        "u_arc_up_in",
        adapter.add_arc(u_bend_c, v_up_c, u_bend_c, v_up_in, u_web_in, v_up_c),
    )
    up_in = check("u_up_in", adapter.add_line(u_bend_c, v_up_in, u_front, v_up_in))
    up_end = check("u_up_end", adapter.add_line(u_front, v_up_in, u_front, v_up_out))
    set_sketch_direct_db(adapter, False)

    # Straight segment orientations.
    for line, rel in (
        (up_out, "horizontal"),
        (web_out, "vertical"),
        (lo_out, "horizontal"),
        (lo_end, "vertical"),
        (lo_in, "horizontal"),
        (web_in, "vertical"),
        (up_in, "horizontal"),
        (up_end, "vertical"),
    ):
        check(f"orient {line}", adapter.add_sketch_constraint(line, None, rel))

    # Closed loop coincident joints (note CCW arc start/end polarity).
    for first, second in (
        (f"{up_out}.end", f"{arc_up_out}.start"),
        (f"{arc_up_out}.end", f"{web_out}.start"),
        (f"{web_out}.end", f"{arc_lo_out}.start"),
        (f"{arc_lo_out}.end", f"{lo_out}.start"),
        (f"{lo_out}.end", f"{lo_end}.start"),
        (f"{lo_end}.end", f"{lo_in}.start"),
        (f"{lo_in}.end", f"{arc_lo_in}.end"),
        (f"{arc_lo_in}.start", f"{web_in}.start"),
        (f"{web_in}.end", f"{arc_up_in}.end"),
        (f"{arc_up_in}.start", f"{up_in}.start"),
        (f"{up_in}.end", f"{up_end}.start"),
        (f"{up_end}.end", f"{up_out}.start"),
    ):
        check(
            f"close {first}-{second}",
            adapter.add_sketch_constraint(first, second, "coincident"),
        )

    # Tangent arc-to-line transitions at all 8 bend tangencies.
    for arc, line in (
        (arc_up_out, up_out),
        (arc_up_out, web_out),
        (arc_lo_out, web_out),
        (arc_lo_out, lo_out),
        (arc_lo_in, lo_in),
        (arc_lo_in, web_in),
        (arc_up_in, web_in),
        (arc_up_in, up_in),
    ):
        check(
            f"tangent {arc}-{line}",
            adapter.add_sketch_constraint(arc, line, "tangent"),
        )

    # Concentric inner/outer bend arcs, equal inner bend radii, flush flange tips.
    check(
        "upper bend concentric",
        adapter.add_sketch_constraint(arc_up_in, arc_up_out, "concentric"),
    )
    check(
        "lower bend concentric",
        adapter.add_sketch_constraint(arc_lo_in, arc_lo_out, "concentric"),
    )
    check(
        "equal inner bend radii",
        adapter.add_sketch_constraint(arc_up_in, arc_lo_in, "equal"),
    )
    check(
        "flush flange free ends",
        adapter.add_sketch_constraint(up_end, lo_end, "collinear"),
    )

    # Six driving dimensions (zero over-constraint).
    dimension_between(
        adapter,
        "origin",
        f"{web_out}.start",
        "horizontal_distance",
        STRAP_T,
        "U-guide web back on strap front",
    )
    sketch.record("UWebBack", '"StrapThick"')
    dimension_between(
        adapter,
        "origin",
        f"{up_out}.start",
        "vertical_distance",
        UPPER_PLATE_DROP,
        "upper flange drop from strap top",
    )
    sketch.record("UpperPlateDrop", '"UpperPlateDrop"')
    dimension_between(
        adapter,
        "origin",
        f"{lo_out}.end",
        "vertical_distance",
        STRAP_RISE,
        "lower flange flush with strap foot",
    )
    sketch.record("UGuideFootY", '"StrapRise"')
    dimension_between(
        adapter,
        f"{web_out}.start",
        f"{up_end}.end",
        "horizontal_distance",
        PLATE_REACH,
        "U-guide flange reach from strap front",
    )
    sketch.record("PlateReach", '"PlateReach"')
    dimension_between(
        adapter,
        f"{up_out}.end",
        f"{up_in}.start",
        "vertical_distance",
        GUIDE_SHEET_T,
        "U-guide sheet thickness",
    )
    sketch.record("PlateThick", '"PlateThick"')
    check(
        "inner bend radius",
        adapter.add_sketch_dimension(arc_up_in, None, "radial", GUIDE_BEND_R_IN),
    )
    sketch.record("GuideBendRIn", '"GuideBendRIn"')

    ensure_fully_defined(adapter, "U-guide profile sketch")
    check("exit_sketch U-guide", adapter.exit_sketch())
    name_last_feature(adapter, "UGuideProfile")
    jobs = sketch.apply(adapter, "UGuideProfile")

    check(
        "extrude U-guide",
        adapter.create_extrusion(
            ExtrusionParameters(
                depth=GUIDE_PLATE_WIDTH,
                both_directions=True,
                merge_result=True,
            )
        ),
    )
    name_last_feature(adapter, "UGuide")
    width_dim = name_dimensions(adapter, "UGuide", ["PlateWidth"])[0]
    return [*jobs, (width_dim, '"PlateWidth"')]


def _cut_guide_slots(adapter) -> list[tuple[str, str]]:
    """Cut both aligned pen-rod slots through upper and lower U-guide flanges in
    one Top-plane cut-extrude ((u, v) = model (x, -z)).

    A construction reference line along the flange front face (v = -PLATE_FRONT_Z,
    u = +/-PlateWidth/2) anchors SlotDepth and ArmWidth to the exact physical
    flange edges while the cut rectangle extends _SLOT_OVERCUT_MM into open air
    so SolidWorks never sees a zero-thickness face coincidence.
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    half_plate = GUIDE_PLATE_WIDTH / 2.0
    half_slot = SLOT_WIDTH / 2.0
    v_bot = SLOT_BOTTOM
    v_front = -PLATE_FRONT_Z
    v_cut = v_front + _SLOT_OVERCUT_MM

    sketch = SketchDims()
    check("create_sketch guide slots", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    front_ref = check(
        "slot front reference",
        adapter.add_line(-half_plate, v_front, half_plate, v_front),
    )
    slot_lines = add_line_chain(
        adapter,
        [
            (-half_slot, v_bot),
            (half_slot, v_bot),
            (half_slot, v_cut),
            (-half_slot, v_cut),
        ],
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, front_ref)

    check("front_ref horizontal", adapter.add_sketch_constraint(front_ref, None, "horizontal"))
    anchor_point_to_origin(
        adapter, f"{front_ref}.end", half_plate, v_front, "front_ref anchor"
    )
    sketch.record("PlateHalfRef", '"PlateWidth" / 2')
    sketch.record("FrontRefZ", '"StrapThick" + "PlateReach"')
    dimension_between(
        adapter,
        f"{front_ref}.start",
        f"{front_ref}.end",
        "horizontal_distance",
        GUIDE_PLATE_WIDTH,
        "front_ref width",
    )
    sketch.record("PlateWidthRef", '"PlateWidth"')

    for line, rel in zip(
        slot_lines, ("horizontal", "vertical", "horizontal", "vertical"), strict=True
    ):
        check(f"slot {line} {rel}", adapter.add_sketch_constraint(line, None, rel))

    dimension_between(
        adapter,
        f"{slot_lines[0]}.start",
        f"{slot_lines[0]}.end",
        "horizontal_distance",
        SLOT_WIDTH,
        "slot width",
    )
    sketch.record("SlotWidth", '"SlotWidth"')
    dimension_between(
        adapter,
        f"{slot_lines[0]}.end",
        f"{front_ref}.end",
        "horizontal_distance",
        ARM_WIDTH,
        "near arm width",
    )
    sketch.record("ArmWidth", '("PlateWidth" - "SlotWidth") / 2')
    dimension_between(
        adapter,
        f"{slot_lines[0]}.start",
        f"{front_ref}.end",
        "vertical_distance",
        SLOT_DEPTH,
        "slot depth",
    )
    sketch.record("SlotDepth", '"SlotDepth"')
    dimension_between(
        adapter,
        f"{front_ref}.end",
        f"{slot_lines[2]}.start",
        "vertical_distance",
        _SLOT_OVERCUT_MM,
        "slot overcut",
    )
    sketch.record("SlotOvercut", None)

    ensure_fully_defined(adapter, "guide slots sketch")
    check("exit_sketch guide slots", adapter.exit_sketch())
    name_last_feature(adapter, "GuideSlotsProfile")
    jobs = sketch.apply(adapter, "GuideSlotsProfile")

    # Top plane normal is +Y; SolidWorks cuts against the sketch normal (-Y)
    # when reverse_direction=False, plunging cleanly through both flanges.
    check(
        "cut guide slots",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=STRAP_RISE + 10.0, reverse_direction=False)
        ),
    )
    name_last_feature(adapter, "GuideSlots")
    return jobs


def _build_hole_pattern_reference(adapter) -> list[tuple[str, str]]:
    """Hidden Front-plane construction sketch carrying the shop-referenced screw
    and pin hole dimensions (from the strap's +X top corner and top edge, plus
    the direct .400 screw pitch) so Detail B imports clean edge-referenced dims.
    """
    sketch = SketchDims()
    check("create_sketch hole pattern ref", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    top_edge = check(
        "ref top edge",
        adapter.add_line(STRAP_TOP_X[1], 0.0, STRAP_TOP_X[0], 0.0),
    )
    screw_row = check(
        "ref screw row",
        adapter.add_line(
            SCREW_HOLES_XY[1][0],
            SCREW_HOLES_XY[1][1],
            SCREW_HOLES_XY[0][0],
            SCREW_HOLES_XY[0][1],
        ),
    )
    pin_col = check(
        "ref pin col",
        adapter.add_line(
            PIN_HOLES_XY[0][0],
            PIN_HOLES_XY[0][1],
            PIN_HOLES_XY[1][0],
            PIN_HOLES_XY[1][1],
        ),
    )
    set_sketch_direct_db(adapter, False)

    for seg in (top_edge, screw_row, pin_col):
        _as_construction(adapter, seg)
    check("ref top horizontal", adapter.add_sketch_constraint(top_edge, None, "horizontal"))
    check("ref screw horizontal", adapter.add_sketch_constraint(screw_row, None, "horizontal"))
    check("ref pin vertical", adapter.add_sketch_constraint(pin_col, None, "vertical"))

    anchor_point_to_origin(
        adapter, f"{top_edge}.start", STRAP_TOP_X[1], 0.0, "ref top-right corner"
    )
    sketch.record("RefTopRightX", '"StrapTopRightX"')
    dimension_between(
        adapter,
        f"{top_edge}.end",
        f"{top_edge}.start",
        "horizontal_distance",
        STRAP_TOP_WIDTH,
        "ref top width",
    )
    sketch.record("RefTopWidth", '"StrapTopRightX" - "StrapTopLeftX"')

    dimension_between(
        adapter,
        f"{screw_row}.start",
        f"{top_edge}.start",
        "horizontal_distance",
        SCREW_FROM_PLUS_X_CORNER[0],
        "screw 2 from +X corner",
    )
    sketch.record("ScrewX1", '"StrapTopRightX" - "Screw2X"')
    dimension_between(
        adapter,
        f"{screw_row}.start",
        f"{top_edge}.start",
        "vertical_distance",
        abs(SCREW_Y),
        "screw row drop from top",
    )
    sketch.record("ScrewY", '-"ScrewY"')
    dimension_between(
        adapter,
        f"{screw_row}.end",
        f"{top_edge}.start",
        "horizontal_distance",
        SCREW_FROM_PLUS_X_CORNER[1],
        "screw 1 from +X corner",
    )
    sketch.record("ScrewX2", '"StrapTopRightX" - "Screw1X"')

    dimension_between(
        adapter,
        f"{pin_col}.start",
        f"{top_edge}.start",
        "horizontal_distance",
        PIN_FROM_PLUS_X_CORNER,
        "pin column from +X corner",
    )
    sketch.record("PinX", '"StrapTopRightX" - "PinX"')
    dimension_between(
        adapter,
        f"{pin_col}.start",
        f"{top_edge}.start",
        "vertical_distance",
        PIN_DROPS[0],
        "upper pin drop",
    )
    sketch.record("Pin1Y", '-"Pin1Y"')
    dimension_between(
        adapter,
        f"{pin_col}.end",
        f"{top_edge}.start",
        "vertical_distance",
        PIN_DROPS[1],
        "lower pin drop",
    )
    sketch.record("Pin2Y", '-"Pin2Y"')

    ensure_fully_defined(adapter, "hole pattern reference sketch")
    check("exit_sketch hole pattern ref", adapter.exit_sketch())
    name_last_feature(adapter, "HolePatternReference")
    jobs = sketch.apply(adapter, "HolePatternReference")
    blank_sketch(adapter, "HolePatternReference")
    ref_feature = _early_bound(
        _early_bound(adapter.currentModel, "IPartDoc").FeatureByName(
            "HolePatternReference"
        ),
        "IFeature",
    )
    if int(ref_feature.Visible) != 1:  # swVisibilityStateHide
        raise RuntimeError("HolePatternReference still visible after BlankSketch")
    return jobs


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (Tools > Equations). mm suffix load-bearing on INCH doc.
    set_global(adapter, "StrapTopLeftX", f"{STRAP_TOP_X[0]}mm")
    set_global(adapter, "StrapTopRightX", f"{STRAP_TOP_X[1]}mm")
    set_global(adapter, "StrapBotHalf", f"{STRAP_BOT_X[1]}mm")
    set_global(adapter, "StrapRise", f"{STRAP_RISE}mm")
    set_global(adapter, "StrapThick", f"{STRAP_T}mm")
    set_global(adapter, "Screw1X", f"{SCREW_HOLES_XY[0][0]}mm")
    set_global(adapter, "Screw2X", f"{SCREW_HOLES_XY[1][0]}mm")
    set_global(adapter, "ScrewY", f"{SCREW_Y}mm")
    set_global(adapter, "PinX", f"{PIN_X}mm")
    set_global(adapter, "Pin1Y", f"{PIN_HOLES_XY[0][1]}mm")
    set_global(adapter, "Pin2Y", f"{PIN_HOLES_XY[1][1]}mm")
    set_global(adapter, "PinDia", f"{PIN_HOLE_DIA}mm")
    set_global(adapter, "PlateThick", f"{GUIDE_SHEET_T}mm")
    set_global(adapter, "GuideBendRIn", f"{GUIDE_BEND_R_IN}mm")
    set_global(adapter, "PlateWidth", f"{GUIDE_PLATE_WIDTH}mm")
    set_global(adapter, "PlateReach", f"{PLATE_REACH}mm")
    set_global(adapter, "UpperPlateDrop", f"{UPPER_PLATE_DROP}mm")
    set_global(adapter, "SlotWidth", f"{SLOT_WIDTH}mm")
    set_global(adapter, "SlotDepth", f"{SLOT_DEPTH}mm")
    set_global(adapter, "SlotCornerR", f"{SLOT_CORNER_R}mm")

    drive_jobs: list[tuple[str, str]] = []

    # 1. Tapered steel strap (Front plane, extruded -Z by STRAP_T).
    strap = SketchDims()
    check("create_sketch strap", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    strap_lines = add_line_chain(adapter, list(STRAP_OUTLINE))
    set_sketch_direct_db(adapter, False)
    define_polygon_chain(
        adapter,
        strap_lines,
        list(STRAP_OUTLINE),
        label="strap",
        dims=strap,
        names=[
            "StrapTopRightX",
            "StrapTopRun",
            "StrapTaperDx",
            "StrapRise",
            "StrapBotWidth",
        ],
        drives=[
            '"StrapTopRightX"',
            '"StrapTopRightX" - "StrapTopLeftX"',
            '-"StrapBotHalf" - "StrapTopLeftX"',
            '"StrapRise"',
            '2 * "StrapBotHalf"',
        ],
    )
    ensure_fully_defined(adapter, "strap sketch")
    check("exit_sketch strap", adapter.exit_sketch())
    name_last_feature(adapter, "StrapProfile")
    drive_jobs += strap.apply(adapter, "StrapProfile")
    check(
        "extrude strap",
        adapter.create_extrusion(
            ExtrusionParameters(depth=STRAP_T, reverse_direction=True)
        ),
    )
    name_last_feature(adapter, "Strap")
    drive_jobs.append(
        (name_dimensions(adapter, "Strap", ["StrapThick"])[0], '"StrapThick"')
    )
    top_w = STRAP_TOP_X[1] - STRAP_TOP_X[0]
    bot_w = STRAP_BOT_X[1] - STRAP_BOT_X[0]
    v_strap = (top_w + bot_w) / 2.0 * STRAP_RISE * STRAP_T
    vol = volume_check(adapter, "strap", v_strap, 0.002 * v_strap)

    # 2. One-piece bent U-guide bracket on the strap front face.
    drive_jobs += _build_u_guide(adapter)
    area_u = (
        2.0 * GUIDE_FLAT_FLANGE_LEN * GUIDE_SHEET_T
        + GUIDE_WEB_FLAT_LEN * GUIDE_SHEET_T
        + 2.0 * (math.pi / 4.0) * (GUIDE_BEND_R_OUT**2 - GUIDE_BEND_R_IN**2)
    )
    v_u = area_u * GUIDE_PLATE_WIDTH
    vol = volume_check(adapter, "strap + U-guide", vol + v_u, 0.01 * v_u)

    # 3. Both aligned pen-rod slots cut through upper and lower flanges at once.
    drive_jobs += _cut_guide_slots(adapter)
    v_slots = 2.0 * GUIDE_SHEET_T * SLOT_WIDTH * SLOT_DEPTH
    vol = volume_check(adapter, "hanger with slots", vol - v_slots, 0.02 * v_slots)

    # 3b. Four milled vertical slot-bottom corner fillets (R.08 MAX).
    lower_mid = STRAP_BOT_Y + GUIDE_SHEET_T / 2.0
    upper_mid = -(UPPER_PLATE_DROP + GUIDE_SHEET_T / 2.0)
    half_slot = SLOT_WIDTH / 2.0
    corner_features = (
        ("UpperSlotCorner", "SlotCornerR", ((-half_slot, upper_mid),)),
        (
            "OtherSlotCorners",
            "OtherSlotCornerR",
            ((half_slot, upper_mid), (-half_slot, lower_mid), (half_slot, lower_mid)),
        ),
    )
    v_corner = (SLOT_CORNER_R**2 - math.pi * SLOT_CORNER_R**2 / 4.0) * GUIDE_SHEET_T
    for feature, dimension, corners in corner_features:
        edges = [[x, y, SLOT_BOTTOM_Z] for x, y in corners]
        check(f"fillet {feature}", adapter.add_fillet(SLOT_CORNER_R, edges))
        name_last_feature(adapter, feature)
        corner_dim = name_dimensions(adapter, feature, [dimension])
        drive_jobs.append((corner_dim[0], '"SlotCornerR"'))
        v_corners = len(corners) * v_corner
        vol = volume_check(
            adapter, f"hanger with {feature}", vol + v_corners, 0.1 * v_corners
        )

    # 4. 2x native #29 (Ø.136) clearance through holes for MHA-SH-VN-52.
    screw_points = [[x, y, STRAP_Z[0]] for x, y in SCREW_HOLES_XY]
    screw_cut = wizard_holes(
        adapter,
        SCREW_HOLE_SPEC,
        screw_points,
        (0.0, 0.0, -1.0),
        "hanger-screw holes (2x #29 clearance)",
        name="ScrewHoles",
        expect_dia_mm=SCREW_HOLE_DIA,
        placement_dims=[
            (("Screw1LocX", '-"Screw1X"'), ("Screw1LocY", '-"ScrewY"')),
            (("Screw2LocX", '"Screw2X"'), ("Screw2LocY", '-"ScrewY"')),
        ],
    )
    drive_jobs += screw_cut.placement_drive_jobs
    v_screws = 2.0 * math.pi * (SCREW_HOLE_DIA / 2.0) ** 2 * STRAP_T
    vol = volume_check(adapter, "hanger with screw holes", vol - v_screws, 1.0)

    # 5. 2x #52 (Ø.0635) through alignment pin holes (match-drilled at assembly).
    # Equal-constrained circles with ONE driving diameter PinHoleDia so Detail B
    # imports "2X Ø.0635" natively from the model with an attached rim leader.
    pin_sketch = SketchDims()
    check("create_sketch pin holes", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    try:
        pin_c1 = check(
            "pin hole 1 circle",
            adapter.add_circle(PIN_HOLES_XY[0][0], PIN_HOLES_XY[0][1], PIN_HOLE_DIA / 2.0),
        )
        pin_c2 = check(
            "pin hole 2 circle",
            adapter.add_circle(PIN_HOLES_XY[1][0], PIN_HOLES_XY[1][1], PIN_HOLE_DIA / 2.0),
        )
    finally:
        set_sketch_direct_db(adapter, False)
    check("pin circles equal", adapter.add_sketch_constraint(pin_c1, pin_c2, "equal"))
    check(
        "pin circles vertical",
        adapter.add_sketch_constraint(
            f"{pin_c1}.center", f"{pin_c2}.center", "vertical_points"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{pin_c1}.center", PIN_HOLES_XY[0][0], PIN_HOLES_XY[0][1], "pin hole 1"
    )
    pin_sketch.record("PinHole1X", '-"PinX"')
    pin_sketch.record("PinHole1Y", '-"Pin1Y"')
    dimension_between(
        adapter,
        "origin",
        f"{pin_c2}.center",
        "vertical_distance",
        abs(PIN_HOLES_XY[1][1]),
        "pin hole 2 y",
    )
    pin_sketch.record("PinHole2Y", '-"Pin2Y"')
    # Attach PinHoleDia to the LOWER pin circle (pin_c2) so its leader exits
    # below the right screw hole in Detail B without crossing the screw leader.
    check(
        "pin hole diameter",
        adapter.add_sketch_dimension(pin_c2, None, "diameter", PIN_HOLE_DIA),
    )
    pin_sketch.record("PinHoleDia", '"PinDia"')
    ensure_fully_defined(adapter, "pin holes sketch")
    check("exit_sketch pin holes", adapter.exit_sketch())
    name_last_feature(adapter, "PinHolesProfile")
    drive_jobs += pin_sketch.apply(adapter, "PinHolesProfile")
    # Front plane normal is +Z; reverse_direction=False cuts -Z through strap.
    check(
        "cut pin holes",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=STRAP_T + 5.0, reverse_direction=False)
        ),
    )
    name_last_feature(adapter, "PinHoles")
    v_pins = 2.0 * math.pi * (PIN_HOLE_DIA / 2.0) ** 2 * STRAP_T
    vol = volume_check(adapter, "hanger with pin holes", vol - v_pins, 1.0)

    # 6. Hidden edge-referenced hole-pattern dimensions + assembly bore axes.
    drive_jobs += _build_hole_pattern_reference(adapter)
    for idx, (sx, sy) in enumerate(SCREW_HOLES_XY, 1):
        name_bore_axis(
            adapter,
            "Right Plane",
            sx,
            "Top Plane",
            sy,
            f"hanger-screw hole {idx}",
        )
        name_last_feature(adapter, f"HangerScrew{idx}Axis")

    # Apply deferred equations and verify neutrality.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(adapter, "driven pen hanger (equations neutral)", vol, 1.0)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, BAR_STEEL)
    report_mass_properties(adapter)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    set_single_limit(
        adapter,
        "UpperSlotCorner",
        "SlotCornerR",
        limit=SLOT_CORNER_R,
        band=SLOT_CORNER_R_BAND,
        tol_type=SLOT_CORNER_R_TOL_TYPE,
    )
    for (feature_name, dimension_name), prefix in DIMENSION_PREFIXES.items():
        set_dimension_prefix(adapter, feature_name, dimension_name, prefix)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    name_octant_views(
        adapter,
        octants={octant_key(*ISOMETRIC_OCTANT): ISOMETRIC_OCTANT},
        label=PART_NAME,
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

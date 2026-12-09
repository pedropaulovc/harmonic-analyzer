r"""Reproduction script: rocker pivot bracket (MHA-CH-08; book ch. 14 pp. 26-27; 2 used).

Black steel L-bracket supporting each end of the rocker pivot shaft atop the
green rocker-arm support (ch14 page002_img01/img02/img07 "pivot"; 2026-09-02
photo re-derive). Per #743 PR2 (Reading 1, user Q4), the visible dome is the
pivot shaft's domed end, so the ear is a plain plate arched EAR_W/2 over the
Ø.257 (F drill) cross-bore with apex at EAR_TOP_Y (#1371: ARCH_LIFT keeps 1.5D
full thread in the apex tap). Fit-up locates the north ear's inner face by DRO
and sets the south ear to ``rocker_bank_layout.EAR_INNER_SPAN``; the rocker
arms float clear of both faces (#3114). One MHA-CH-VN-53 #4-40 set screw drops
through each arch apex onto the shaft flat (user, 2026-10-10).

The channel assembly places the north bracket as identity and flips the south
bracket Ry(180) about its bore axis so both feet run outboard (user-approved
sketch, 2026-10-09). One part serves both sides (#1341, option A), ending flush
with the south support face and short of the north one (``ch_pivot_bracket_sides``
derives ``FootZ1`` and ``HoleZ``).

Layout (part frame, section in ``ch_pivot_bracket_spec``): seat at y = 0,
origin under the bore on the seat plane. Foot is FOOT_W (X) x FOOT_H (Y) over
FOOT_Z0..FootZ1 (Z); ear is EAR_W (= FOOT_W, flush sides) x EAR_T (Z) centred
on the origin, built from a block to BORE_H + ARCH_LIFT plus a Ø EAR_W boss
whose upper half forms the arch (arbor-pedestal crown idiom). Features: Ø
BORE_DIA cross-bore along Z, #4-40 apex tap into the bore (``SetScrewTap``),
foot hold-down hole on x = 0 located from FOOT_Z0 (``HoleStation``), and
foot-to-ear inside corner chamfer at its MAX leg (``CornerChamfer``).

Drawing contract (``ch_pivot_bracket_drawing_spec``): four hidden reference
sketches carry lateral bore/hole offsets off the west face, tap station off the
inboard face, and overall height off the seat; the model owns drawing marks,
decimal places, tolerances, and seat surface finish.

Volume (``V_TOTAL``): foot + ear block + arch half-disc - bore - apex tap drill
(``V_TAP``) - hold-down hole + corner chamfer triangle (``V_CORNER``).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_ch_pivot_bracket.py
"""

from __future__ import annotations

import math
import sys

from _appearance import PANEL_BLACK, apply_color, apply_material
from _check import check
from _com import _early_bound, _read_member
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
from _sketch_chains import define_rectilinear_chain
from _sketch_circle import define_circle
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import _named_dimension, apply_drawing_precision
from _hole_spec import blind_cut_dia_mm
from _holes import cross_hole_volume_mm3, wizard_hole_on_cylinder
from _part_pmi import author_part_pmi
import _telemetry
from ch_pivot_bracket_drawing_spec import (
    CORNER_CHAMFER_MAX,
    CORNER_CHAMFER_SUFFIX,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    REFERENCE_SKETCHES,
    SURFACE_FINISHES,
)
from ch_pivot_bracket_sides import FOOT_LEN, FOOT_Z1, HOLE_STATION, HOLE_Z
from ch_pivot_bracket_spec import (
    ARCH_LIFT,
    BORE_DIA,
    BORE_H,
    EAR_ARCH_R,
    EAR_T,
    EAR_TOP_Y,
    EAR_W,
    FOOT_H,
    FOOT_W,
    FOOT_Z0,
    HOLE_DIA,
    SET_SCREW_HOLE_SPEC,
)


PART_NAME = "ch-pivot-bracket"
MATERIAL = "Plain Carbon Steel"  # black-finished steel (ch14 p.27)

V_FOOT = FOOT_W * FOOT_H * FOOT_LEN
# The ear block sits on the foot top, as wide as the foot: its sides merge
# into the foot's, so the part stays one body and the volumes simply add. It
# rises to the arch's centre, ARCH_LIFT over the bore.
ARCH_CENTER_Y = BORE_H + ARCH_LIFT
V_BLOCK = EAR_W * (ARCH_CENTER_Y - FOOT_H) * EAR_T
V_ARCH = 0.5 * math.pi * EAR_ARCH_R**2 * EAR_T  # the boss's upper half
V_BORE = math.pi * (BORE_DIA / 2.0) ** 2 * EAR_T
V_HOLE = math.pi * (HOLE_DIA / 2.0) ** 2 * FOOT_H
# The apex tap's drill runs on x = 0 from the arch down to the bore: half of
# the arch's perpendicular cross-hole volume, the straight drill over the
# ARCH_LIFT between the arch's centre and the bore's, less half of the bore's
# (the arbor pedestal's crown-minus-bore idiom, its two axes ARCH_LIFT apart).
TAP_DRILL_DIA = blind_cut_dia_mm(SET_SCREW_HOLE_SPEC)
V_TAP = (
    cross_hole_volume_mm3(TAP_DRILL_DIA, 2.0 * EAR_ARCH_R)
    - cross_hole_volume_mm3(TAP_DRILL_DIA, BORE_DIA)
) / 2.0 + math.pi * (TAP_DRILL_DIA / 2.0) ** 2 * ARCH_LIFT
# The foot-to-ear inside corner's chamfer adds its triangle, C^2 / 2, along
# the ear's width.
V_CORNER = CORNER_CHAMFER_MAX**2 / 2.0 * EAR_W
V_TOTAL = V_FOOT + V_BLOCK + V_ARCH - V_BORE - V_TAP - V_HOLE + V_CORNER
if EAR_ARCH_R != EAR_W / 2.0 or ARCH_CENTER_Y - EAR_ARCH_R <= FOOT_H:
    raise AssertionError("the ear boss must be the block's width and clear the foot")
if EAR_W > FOOT_W:
    raise AssertionError("the ear must not overhang the foot's sides")
if abs(ARCH_CENTER_Y + EAR_ARCH_R - EAR_TOP_Y) > 1e-9:
    raise AssertionError("the arch apex must be the ear top the tap starts on")
if not 0.0 < ARCH_LIFT < BORE_DIA / 2.0:
    raise AssertionError("the arch centre must stand over the bore, inside it")

# Drawing-reference lines (ch_pivot_bracket_drawing_spec.REFERENCE_SKETCHES):
# (sketch, plane, dimension, start, end, orientation, value, drives) in sketch
# coordinates (Top y = -Z, Front y = +Y). Each starts on a real feature
# (drawing-guidelines.md rule 10: west face, inboard ear face, or seat).
# ``drives`` binds the value dimension and start-point origin anchors to globals.
REFERENCE_LINES = (
    (
        "BoreLateralReference",
        "Front",
        "BoreLateral",
        (-FOOT_W / 2.0, 0.0),
        (0.0, 0.0),
        "horizontal",
        FOOT_W / 2.0,
        ('"FootW" / 2', '"FootW" / 2'),
    ),
    (
        # Along the foot's free end edge, west side to the hole's x = 0.
        "HoleLateralReference",
        "Top",
        "HoleLateral",
        (-FOOT_W / 2.0, -FOOT_Z1),
        (0.0, -FOOT_Z1),
        "horizontal",
        FOOT_W / 2.0,
        ('"FootW" / 2', '"FootW" / 2', '"FootZ1"'),
    ),
    (
        # Along the east side face, inboard face to the tap's z = 0.
        "SetScrewReference",
        "Top",
        "SetScrewLocation",
        (FOOT_W / 2.0, -FOOT_Z0),
        (FOOT_W / 2.0, 0.0),
        "vertical",
        -FOOT_Z0,
        ('"EarT" / 2', '"FootW" / 2', '"EarT" / 2'),
    ),
    (
        # Up the tap's axis, the seat to the arch apex.
        "HeightReference",
        "Front",
        "OverallHeight",
        (0.0, 0.0),
        (0.0, EAR_TOP_Y),
        "vertical",
        EAR_TOP_Y,
        ('"TopH"',),
    ),
)
if tuple(row[0] for row in REFERENCE_LINES) != REFERENCE_SKETCHES:
    raise AssertionError("REFERENCE_LINES and REFERENCE_SKETCHES disagree")


def _as_construction(adapter, entity_id: str) -> None:
    """Flag a registered sketch line as construction geometry (setter lives on
    base ISketchSegment, not the derived ISketchLine bound in the registry)."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _reference_line(
    adapter, sketch, plane, dimension, start, end, orientation, value, drives
) -> list[tuple[str, str]]:
    """Create a hidden reference sketch with a construction line of length
    ``value`` and return its deferred drive jobs (build_dt_arbor_pedestal idiom)."""
    check(f"create_sketch {sketch}", adapter.create_sketch(plane))
    # Direct-to-DB: the line lies on an outline edge and runs along a sketch
    # axis direction, so creation-time inference would snap in the relations
    # added below and over-define the sketch.
    set_sketch_direct_db(adapter, True)
    line = check(f"{sketch} line", adapter.add_line(*start, *end))
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, line)
    check(
        f"{sketch} {orientation}",
        adapter.add_sketch_constraint(line, None, orientation),
    )
    dimension_between(
        adapter,
        f"{line}.start",
        f"{line}.end",
        f"{orientation}_distance",
        value,
        sketch,
    )
    anchor_point_to_origin(adapter, f"{line}.start", *start, sketch)
    ensure_fully_defined(adapter, f"{sketch} sketch")
    check(f"exit_sketch {sketch}", adapter.exit_sketch())
    name_last_feature(adapter, sketch)
    names = [dimension, *(f"{dimension}Anchor{i}" for i in range(1, len(drives)))]
    full = name_dimensions(adapter, sketch, names)
    dimension_value = _early_bound(
        adapter.currentModel.Parameter(full[0]), "IDimension"
    ).SystemValue
    measured = float(dimension_value) * 1000.0
    if abs(measured - value) > 1e-6:
        raise RuntimeError(f"{full[0]} measures {measured:g} mm, expected {value:g} mm")
    return list(zip(full, drives, strict=True))


@_telemetry.traced("appearance.hide_reference_sketches")
def _hide_reference_sketches(adapter) -> None:
    """Blank the drawing-reference sketches and prove each one reads hidden."""
    for name in REFERENCE_SKETCHES:
        blank_sketch(adapter, name)
    part = _early_bound(adapter.currentModel, "IPartDoc")
    shown = {
        name: visible
        for name in REFERENCE_SKETCHES
        # swVisibilityState_e: 1 hidden
        if (visible := int(_read_member(part.FeatureByName(name), "Visible"))) != 1
    }
    if shown:
        raise RuntimeError(f"reference sketches still visible after blanking: {shown}")


def _corner_chamfer_max_text(adapter) -> None:
    """CornerChamfer as the single limit ".020 X 45° MAX": the model leg (the
    limit) with the suffix authored on lane 2 and no native tolerance
    (build_pd_transgear_arm's spot-face corner)."""
    label = "CornerChamfer@CornerChamferProfile"
    display, dimension = _named_dimension(adapter, "CornerChamferProfile", "CornerChamfer")
    value = float(dimension.SystemValue)
    if not math.isclose(value, CORNER_CHAMFER_MAX / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {value * 1000.0:.7f} is not the limit {CORNER_CHAMFER_MAX}"
        )
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    if int(tolerance.Type) != 0:  # swTolType_e.swTolNONE
        raise RuntimeError(f"{label}: carries native tolerance type {int(tolerance.Type)}")
    display = _early_bound(display, "IDisplayDimension")
    display.SetText(2, CORNER_CHAMFER_SUFFIX)  # swDimensionTextSuffix
    if str(display.GetText(2) or "") != CORNER_CHAMFER_SUFFIX:
        raise RuntimeError(f"{label}: its suffix did not persist")
    _telemetry.success(f"{label}: suffix {CORNER_CHAMFER_SUFFIX!r}")


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (Tools > Equations); mm suffix required in an inch doc.
    set_global(adapter, "FootW", f"{FOOT_W}mm")
    set_global(adapter, "FootH", f"{FOOT_H}mm")
    set_global(adapter, "FootZ1", f"{FOOT_Z1}mm")
    set_global(adapter, "HoleZ", f"{HOLE_Z}mm")
    set_global(adapter, "EarW", f"{EAR_W}mm")
    set_global(adapter, "EarT", f"{EAR_T}mm")
    set_global(adapter, "BoreH", f"{BORE_H}mm")
    set_global(adapter, "TopH", f"{EAR_TOP_Y}mm")
    set_global(adapter, "BoreDia", f"{BORE_DIA}mm")
    set_global(adapter, "HoleDia", f"{HOLE_DIA}mm")
    set_global(adapter, "CornerChamfer", f"{CORNER_CHAMFER_MAX}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Foot: Top-plane rectangle (sketch y = -Z), x in +-W/2, z in FOOT_Z0..FootZ1,
    # extruded +Y by FOOT_H (magnifying-bracket Top-sketch idiom).
    half_w = FOOT_W / 2.0
    foot_z1 = FOOT_Z1
    foot = SketchDims()
    check("create_sketch foot", adapter.create_sketch("Top"))
    rect = [
        (-half_w, -foot_z1),
        (half_w, -foot_z1),
        (half_w, -FOOT_Z0),
        (-half_w, -FOOT_Z0),
    ]
    lines = add_line_chain(adapter, rect)
    define_rectilinear_chain(
        adapter, lines, rect, label="foot", dims=foot,
        names=["FootW", "FootLen", "FootAnchorX", "FootAnchorZ"],
        drives=['"FootW"', '"FootZ1" + "EarT" / 2', '"FootW" / 2', '"FootZ1"'],
    )
    ensure_fully_defined(adapter, "foot sketch")
    check("exit_sketch foot", adapter.exit_sketch())
    name_last_feature(adapter, "FootProfile")
    drive_jobs += foot.apply(adapter, "FootProfile")
    check(
        "extrude foot",
        adapter.create_extrusion(ExtrusionParameters(depth=FOOT_H)),
    )
    name_last_feature(adapter, "Foot")
    foot_ht_dim = name_dimensions(adapter, "Foot", ["FootHt"])
    drive_jobs.append((foot_ht_dim[0], '"FootH"'))
    expected = V_FOOT
    volume_check(adapter, "foot", expected, 0.005 * expected)

    # Ear block: Front-plane rectangle x in +-EAR_W/2, y from FOOT_H to
    # ARCH_CENTER_Y, extruded mid-plane (EAR_T) flush with foot sides.
    half_e = EAR_W / 2.0
    ear = SketchDims()
    check("create_sketch ear", adapter.create_sketch("Front"))
    ear_rect = [
        (-half_e, FOOT_H),
        (half_e, FOOT_H),
        (half_e, ARCH_CENTER_Y),
        (-half_e, ARCH_CENTER_Y),
    ]
    ear_lines = add_line_chain(adapter, ear_rect)
    define_rectilinear_chain(
        adapter, ear_lines, ear_rect, label="ear", dims=ear,
        names=["EarW", "EarRise", "EarAnchorX", "EarAnchorZ"],
        drives=[
            '"EarW"',
            '"TopH" - "EarW" / 2 - "FootH"',
            '"EarW" / 2',
            '"FootH"',
        ],
    )
    ensure_fully_defined(adapter, "ear sketch")
    check("exit_sketch ear", adapter.exit_sketch())
    name_last_feature(adapter, "EarProfile")
    drive_jobs += ear.apply(adapter, "EarProfile")
    check(
        "extrude ear",
        adapter.create_extrusion(
            ExtrusionParameters(depth=EAR_T, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Ear")
    # The ear thickness carries its +/-.004 band natively: named so the band
    # selects it by name (the MHA-CH-03 ForkThick idiom).
    ear_thick_dim = name_dimensions(adapter, "Ear", ["EarThick"])
    drive_jobs.append((ear_thick_dim[0], '"EarT"'))
    expected += V_BLOCK
    volume_check(adapter, "ear block", expected, 0.005 * V_BLOCK)

    # Ear arch: full Ø EAR_W boss centred at ARCH_CENTER_Y (arbor-pedestal
    # crown idiom; lower half merges into the ear block). Sized as a radius so
    # the drawing imports R directly without flipping diameter to radial.
    arch = SketchDims()
    check("create_sketch arch", adapter.create_sketch("Front"))
    define_circle(
        adapter, 0.0, ARCH_CENTER_Y, EAR_ARCH_R, "ear arch",
        dims=arch, names=("ArchCx", "ArchCz", "ArchRadius"),
        drives=(None, '"TopH" - "EarW" / 2', '"EarW" / 2'),
        size_dimension="radius",
    )
    ensure_fully_defined(adapter, "arch sketch")
    check("exit_sketch arch", adapter.exit_sketch())
    name_last_feature(adapter, "ArchProfile")
    drive_jobs += arch.apply(adapter, "ArchProfile")
    check(
        "extrude arch",
        adapter.create_extrusion(
            ExtrusionParameters(depth=EAR_T, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Arch")
    expected += V_ARCH
    volume_check(adapter, "ear arch", expected, 0.01 * V_ARCH)

    # Shaft cross-bore along Z at (0, BORE_H), through the ear.
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter, 0.0, BORE_H, BORE_DIA / 2.0, "shaft bore",
        dims=bore, names=("BoreCx", "BoreCz", "ShaftBoreDia"),
        drives=(None, '"BoreH"', '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "ShaftBoreProfile")
    drive_jobs += bore.apply(adapter, "ShaftBoreProfile")
    check(
        "cut bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=EAR_T + 2.0, both_directions=True)
        ),
    )
    name_last_feature(adapter, "ShaftBore")
    expected -= V_BORE
    volume_check(adapter, "shaft bore", expected, 0.02 * V_BORE)

    # Apex set-screw tap (user, 2026-10-10): native #4-40 tapped hole drilled
    # radially through the arch apex on z = 0, stopped at the shaft bore
    # (build_dt_arbor_pedestal apex-tap idiom). Front and Right planes pin the
    # placement point to the apex.
    wizard_hole_on_cylinder(
        adapter,
        SET_SCREW_HOLE_SPEC,
        [0.0, EAR_TOP_Y, 0.0],
        "apex set-screw tap (#4-40)",
        name="SetScrewTap",
        point_planes=("Front Plane", "Right Plane"),
    )
    expected -= V_TAP
    volume_check(adapter, "apex set-screw tap", expected, 0.03 * V_TAP)

    # Hold-down hole through the foot: a Top-plane circle on x = 0 (sketch
    # (u, v) = model (X, -Z)), cut both ways past the foot height. A
    # construction line on x = 0 from the ear's inboard face (FOOT_Z0, the
    # face fit-up sets and the S4 hold's Z0) to the hole centre carries the
    # station, HoleStation = HoleZ + EarT / 2 (build_pd_transgear_disc_hub's
    # oil-hole station idiom); the circle's centre sits on its end.
    hole_z = HOLE_Z
    hole = SketchDims()
    check("create_sketch hole", adapter.create_sketch("Top"))
    set_sketch_direct_db(adapter, True)
    station = check(
        "hold-down hole station line",
        adapter.add_line(0.0, -FOOT_Z0, 0.0, -hole_z),
    )
    set_sketch_direct_db(adapter, False)
    _as_construction(adapter, station)
    check(
        "hold-down hole station vertical",
        adapter.add_sketch_constraint(station, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter, f"{station}.start", 0.0, -FOOT_Z0, "hole datum at the inboard face"
    )
    hole.record("HoleDatum", '"EarT" / 2')
    dimension_between(
        adapter,
        f"{station}.start",
        f"{station}.end",
        "vertical_distance",
        HOLE_STATION,
        "hold-down hole station from the ear's inboard face",
    )
    hole.record("HoleStation", '"HoleZ" + "EarT" / 2')
    sketch_mgr = adapter.currentSketchManager
    prev_add_to_db = bool(sketch_mgr.AddToDB)
    sketch_mgr.AddToDB = True
    try:
        circle = check(
            "hold-down hole circle",
            adapter.add_circle(0.0, -hole_z, HOLE_DIA / 2.0),
        )
    finally:
        sketch_mgr.AddToDB = prev_add_to_db
    check(
        "hold-down hole centre on the station",
        adapter.add_sketch_constraint(
            f"{circle}.center", f"{station}.end", "coincident"
        ),
    )
    check(
        "hold-down hole diameter",
        adapter.add_sketch_dimension(circle, None, "diameter", HOLE_DIA),
    )
    hole.record("HoleDia", '"HoleDia"')
    ensure_fully_defined(adapter, "hole sketch")
    check("exit_sketch hole", adapter.exit_sketch())
    name_last_feature(adapter, "HoleProfile")
    drive_jobs += hole.apply(adapter, "HoleProfile")
    check(
        "cut hole",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.0 * FOOT_H + 2.0, both_directions=True)
        ),
    )
    name_last_feature(adapter, "HoldDownHole")
    expected -= V_HOLE
    volume_check(adapter, "hold-down hole", expected, 0.02 * V_HOLE)

    # Foot-to-ear inside corner (drawing-guidelines.md rule 16; owner ruling
    # 2026-12-09, #4073): a 45-degree chamfer at its MAX leg, .020, the Haas
    # 03-0060's own corner chamfer, clear of the hold-down head. A triangle
    # on Right (sketch x = model -Z, y = Y) at the ear's outboard face and the
    # foot top, extruded mid-plane across the ear's width; the leg along the
    # foot top prints (the arbor key's sketch-profile chamfer), the equal leg
    # up the face holds the 45 degrees.
    corner = SketchDims()
    check("create_sketch corner chamfer", adapter.create_sketch("Right"))
    face_u = -EAR_T / 2.0
    set_sketch_direct_db(adapter, True)
    leg_foot, _hypotenuse, leg_face = add_line_chain(
        adapter,
        [
            (face_u, FOOT_H),
            (face_u - CORNER_CHAMFER_MAX, FOOT_H),
            (face_u, FOOT_H + CORNER_CHAMFER_MAX),
        ],
    )
    set_sketch_direct_db(adapter, False)
    for line, relation in ((leg_foot, "horizontal"), (leg_face, "vertical")):
        check(
            f"corner chamfer {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    dimension_between(
        adapter, f"{leg_foot}.start", f"{leg_foot}.end", "horizontal_distance",
        CORNER_CHAMFER_MAX, "corner chamfer leg along the foot top",
    )
    corner.record("CornerChamfer", '"CornerChamfer"')
    dimension_between(
        adapter, f"{leg_face}.start", f"{leg_face}.end", "vertical_distance",
        CORNER_CHAMFER_MAX, "corner chamfer leg up the outboard face",
    )
    corner.record("CornerChamferHeight", '"CornerChamfer"')
    anchor_point_to_origin(
        adapter, f"{leg_foot}.start", face_u, FOOT_H, "corner chamfer at the corner"
    )
    corner.record("CornerChamferAnchorZ", '"EarT" / 2')
    corner.record("CornerChamferAnchorY", '"FootH"')
    ensure_fully_defined(adapter, "corner chamfer sketch")
    check("exit_sketch corner chamfer", adapter.exit_sketch())
    name_last_feature(adapter, "CornerChamferProfile")
    drive_jobs += corner.apply(adapter, "CornerChamferProfile")
    check(
        "extrude corner chamfer",
        adapter.create_extrusion(
            ExtrusionParameters(depth=EAR_W, both_directions=True)
        ),
    )
    name_last_feature(adapter, "CornerChamfer")
    chamfer_width = name_dimensions(adapter, "CornerChamfer", ["CornerChamferWidth"])
    drive_jobs.append((chamfer_width[0], '"EarW"'))
    expected += V_CORNER
    volume_check(adapter, "foot-to-ear corner chamfer", expected, 0.1 * V_CORNER)

    for row in REFERENCE_LINES:
        drive_jobs += _reference_line(adapter, *row)

    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven bracket (equations neutral)", V_TOTAL, 0.005 * V_TOTAL
    )
    _hide_reference_sketches(adapter)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, PANEL_BLACK)

    # Decimal places carry the tolerance statement on the part
    # (drawing-simplicity-policy.md). Ear thickness, tap station, foot length,
    # and hold-down station use title-block tolerances (fit audit census,
    # MHA-CH-08); the F-drilled cross-bore uses DRILLED HOLES (owner ruling
    # 2026-11-24, fit audit question 1) with no native band.
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    _corner_chamfer_max_text(adapter)

    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(adapter, PART_NAME)
    return save_part_and_images(adapter, PART_NAME)

if __name__ == "__main__":
    sys.exit(run_build(build))

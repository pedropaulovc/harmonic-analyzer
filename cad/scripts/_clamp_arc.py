r"""Shared builder for the front and back column-clamp semi-arc shells (book ch. 21/22).

Each platen-bar clamp is a black, 1018-bar two-piece collar wrapping a Ø25.4
column (ch30 p005) with flanking ear screws (ch30 p002). Local frame: clamp axis
along X (rotated to machine -Z in assembly), column axis along Y through the
origin, ears at z +-17.5. The front arc spans x 0..depth (relief opening -X);
the back arc spans x -depth..-grip_offset (relief opening +X) so the mating
faces keep a clamping gap when tightened.
"""

from __future__ import annotations

import math
from typing import Any

from _appearance import PANEL_BLACK, apply_color, apply_material
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _rebuild import force_rebuild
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
from _holes import HoleSpec, blind_cut_dia_mm, wizard_holes

ARC_WIDTH = 48.006  # 1.890: lateral (Z) span, ear tip to ear tip (old collar OD)
ARC_HALF_H = 8.001  # .315: .630 tall along the column, like the old one-piece collar
COLUMN_BORE = 25.6032  # 1.008: half-cylinder relief: slides on the Ø1.000 column
EAR_HOLE_Z = 17.5006  # .689: ear screw line flanks the column (ch30 p002 heads)
MATERIAL = "Plain Carbon Steel"  # AISI 1018 bar (#4696 Q-D); see _appearance.apply_material

# Ear-hole placement in sketch coordinates (x along model z, y along model y).
# EAR_HOLE_Y=0 uses an origin relation so both ears share one height.
EAR_HOLE_Y = 0.0
EAR_PLACEMENT = (
    (("EarHole1Z", '"EarHoleZ"'), (None, None)),
    (("EarHole2Z", '"EarHoleZ"'), (None, None)),
)
# Hidden Right-plane reference sketch carrying the printed ear height from the
# bottom face (-ArcHalfH) to ear 1's centre (Right-plane (x, y) -> model (-z, y)).
EAR_HEIGHT_REFERENCE = "EarHeightReference"
EAR_HEIGHT_DIMENSION = "EarHoleHeight"
EAR_HEIGHT_LINE = ((-EAR_HOLE_Z, -ARC_HALF_H), (-EAR_HOLE_Z, EAR_HOLE_Y))


def build_arc(
    adapter: Any,
    *,
    part_name: str,
    depth: float,
    front: bool,
    hole_spec: HoleSpec,
    grip_offset: float = 0.0,
) -> None:
    """Build one unsaved semi-arc shell (front: x 0..depth; back: x -depth..-grip_offset).

    Names ``Height@Block``, ``EarHole1Z``/``EarHole2Z@EarHoles``, and
    ``EarHoleHeight@EarHeightReference`` for drawing callouts. Leaves the part
    unsaved so the caller applies drawing metadata and saves once.
    """
    if front and grip_offset != 0.0:
        raise ValueError("only the back arc's mating face is offset from the axis")
    if not front and not 0.0 < grip_offset < COLUMN_BORE / 2.0:
        raise ValueError(
            f"back arc grip offset {grip_offset} must lie inside the bore radius"
        )
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(part_name), label=part_name)

    # Global variables (Tools > Equations); the mm suffix is required in inch documents.
    set_global(adapter, "ArcDepth", f"{depth}mm")
    set_global(adapter, "ArcWidth", f"{ARC_WIDTH}mm")
    set_global(adapter, "ArcHalfH", f"{ARC_HALF_H}mm")
    set_global(adapter, "ColumnBore", f"{COLUMN_BORE}mm")
    set_global(adapter, "EarHoleZ", f"{EAR_HOLE_Z}mm")
    if not front:
        set_global(adapter, "ArcGripOffset", f"{grip_offset}mm")

    drive_jobs: list[tuple[str, str]] = []

    x0, x1 = (0.0, depth) if front else (-depth, -grip_offset)

    # Block footprint on the Top plane (x depth, z lateral), extruded the
    # collar height about the bar's centre plane. Emission order (rectilinear
    # chain): seg0 depth, seg1 width, then the non-zero anchor coords. The
    # front anchors vertex 0 (x0, -W/2) on the column-axis plane (z only); the
    # back anchors vertex 1 (x1, -W/2) on its mating face, so the face's
    # offset from the column axis is one direct dimension (GripOffset), not
    # the difference of two others.
    block = SketchDims()
    check("create_sketch block", adapter.create_sketch("Top"))
    rect = [
        (x0, -ARC_WIDTH / 2.0),
        (x1, -ARC_WIDTH / 2.0),
        (x1, ARC_WIDTH / 2.0),
        (x0, ARC_WIDTH / 2.0),
    ]
    lines = add_line_chain(adapter, rect)
    if front:
        anchor = 0
        anchor_names = ["AnchorZ"]
        anchor_drives = ['"ArcWidth" / 2']
        depth_drive = '"ArcDepth"'
    else:
        anchor = 1
        anchor_names = ["GripOffset", "AnchorZ"]
        anchor_drives = ['"ArcGripOffset"', '"ArcWidth" / 2']
        depth_drive = '"ArcDepth" - "ArcGripOffset"'
    define_rectilinear_chain(
        adapter, lines, rect, anchor, label="block", dims=block,
        names=["Depth", "Width", *anchor_names],
        drives=[depth_drive, '"ArcWidth"', *anchor_drives],
    )
    ensure_fully_defined(adapter, "block sketch")
    check("exit_sketch block", adapter.exit_sketch())
    name_last_feature(adapter, "BlockProfile")
    drive_jobs += block.apply(adapter, "BlockProfile")
    check(
        "extrude block",
        adapter.create_extrusion(
            ExtrusionParameters(depth=2.0 * ARC_HALF_H, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Block")
    drive_jobs.append(
        (name_dimensions(adapter, "Block", ["Height"])[0], '"ArcHalfH" * 2')
    )
    expected = (x1 - x0) * ARC_WIDTH * 2.0 * ARC_HALF_H
    volume_check(adapter, "block", expected, 0.005 * expected)

    # Column relief: the Ø25.6 cylinder about the origin Y axis cut through.
    # The block sits on one side of the column-axis plane, so the circular
    # segment beyond the mating face leaves it: the half-disc for the front,
    # the segment past the chord grip_offset from the axis for the back.
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Top"))
    define_circle(
        adapter, 0.0, 0.0, COLUMN_BORE / 2.0, "column bore", dims=bore,
        names=("BoreCx", "BoreCz", "BoreDia"),
        drives=(None, None, '"ColumnBore"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    drive_jobs += bore.apply(adapter, "BoreProfile")
    check(
        "cut column relief",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=4.0 * ARC_HALF_H, both_directions=True)
        ),
    )
    name_last_feature(adapter, "ColumnRelief")
    # Circular segment past the mating-face chord, `mating_d` from the axis.
    bore_r = COLUMN_BORE / 2.0
    mating_d = 0.0 if front else grip_offset
    segment_area = bore_r**2 * math.acos(mating_d / bore_r) - mating_d * math.sqrt(
        bore_r**2 - mating_d**2
    )
    expected -= segment_area * 2.0 * ARC_HALF_H
    volume_check(adapter, "column relief", expected, 0.01 * expected)

    # Ear screw holes: one 2-instance Hole Wizard feature through the outer X face
    # (+X front, -X back) at z=+-EAR_HOLE_Z, y=0. Placed on the prismatic body;
    # placement sketch x runs along model z and y along model y.
    ear_normal = (1.0, 0.0, 0.0) if front else (-1.0, 0.0, 0.0)
    ear_face_x = depth if front else -depth
    ears = wizard_holes(
        adapter,
        hole_spec,
        [
            [ear_face_x, EAR_HOLE_Y, EAR_HOLE_Z],
            [ear_face_x, EAR_HOLE_Y, -EAR_HOLE_Z],
        ],
        ear_normal,
        f"clamp ear holes ({hole_spec.size} {hole_spec.kind})",
        name="EarHoles",
        placement_dims=list(EAR_PLACEMENT),
    )
    drive_jobs += ears.placement_drive_jobs
    ear_dia = blind_cut_dia_mm(hole_spec)
    expected -= 2.0 * math.pi * (ear_dia / 2.0) ** 2 * (x1 - x0)
    volume_check(adapter, "ear holes", expected, 0.01 * expected)

    # Hidden reference sketch (drawing-simplicity-policy.md) carrying the printed
    # ear height from the bottom face (-ArcHalfH) to ear 1's centre. Direct-to-DB
    # prevents creation-time inference from adding duplicate relations.
    (bottom_x, bottom_y), (top_x, top_y) = EAR_HEIGHT_LINE
    height_ref = SketchDims()
    check("create_sketch ear height reference", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    height_line = check(
        "ear height reference line",
        adapter.add_centerline(bottom_x, bottom_y, top_x, top_y),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "ear height reference vertical",
        adapter.add_sketch_constraint(height_line, None, "vertical"),
    )
    anchor_point_to_origin(
        adapter, f"{height_line}.end", top_x, top_y, "ear 1 centre height"
    )
    height_ref.record("EarHeightStation", '"EarHoleZ"')
    dimension_between(
        adapter,
        f"{height_line}.start",
        f"{height_line}.end",
        "vertical_distance",
        top_y - bottom_y,
        "ear hole height",
    )
    height_ref.record(EAR_HEIGHT_DIMENSION, '"ArcHalfH"')
    ensure_fully_defined(adapter, "ear height reference sketch")
    check("exit_sketch ear height reference", adapter.exit_sketch())
    name_last_feature(adapter, EAR_HEIGHT_REFERENCE)
    drive_jobs += height_ref.apply(adapter, EAR_HEIGHT_REFERENCE)
    # Saved hidden so no part image or assembly renders it (#880); each print
    # shows it in its split-face view only (_drawing_hidden_sketches).
    blank_reference_sketches(adapter, (EAR_HEIGHT_REFERENCE,))

    # Deferred drive equations, then re-check neutrality (each evaluates to
    # the as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, f"driven {part_name} (equations neutral)", expected, 0.01 * expected
    )

    apply_material(adapter, MATERIAL)
    apply_color(adapter, PANEL_BLACK)
    report_mass_properties(adapter)

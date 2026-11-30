r"""Reproduction script: amplitude bar (book ch. 15, pp. 30-33).

One of the 20 polished-steel bars (~81 cm long, 1/4" square) setting each
channel's Fourier coefficient. The bottom notch rides the rocker arm; the
deeper top notch straddles the channel lever and hangs from the MHA-SH-VN-58
bar pivot pin pressed through the top pin hole (M6.3 layout: bars run up the
spine from the rocker bank to the top-lever bank).

Dimensions (cad/DIMENSIONS.md "Chapter 15"): 1/4" width is book-annotated; the
32" (812.8 mm) length is shortened at the top by the fulcrum keepers' drop from
the legacy frame top (2026-08-02 top-frame rederive: 4.5 mm to 808.3; #290
plane snap: 808.2932, ch_amplitude_bar_spec), preserving foot/arc contact and
the d=0 rest pose. Notch widths come from ch_amplitude_bar_spec (foot .104 on
the .098 rocker strap, #3114); the top pin hole is derived (M6.3). Audit
verdict: PASS. Sheet prints decimal inch (#290, ``drawing_unit: in``).

Profile (Front plane, length along +Y, origin at bottom-left) is a 12-segment
chain with centred end slots, extruded +Z (0..6.35). The top pin hole
(Ø.0779/.0775 limits reamed press hole for the 5/64 pin) runs along global X
through the top-slot cheeks at .25 below the bar top, mid-depth (Z = 3.175).
Because a Right-plane sketch maps local +X to global -Z, the circle centre sits
at ``sketch_x = -BarDepth/2``, and the removed volume is checked against
analytic. The same sketch carries a construction line along the bar's top edge
for the hole drop datum and square-section dimension in the right side view.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_ch_amplitude_bar.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material, apply_color, BAR_STEEL
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _paths import IN
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    anchor_point_to_point,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_bilateral_tolerance, set_dimension_symmetric_tolerance
from _fit_deviations import deviations
from _part_pmi import author_part_pmi
from _saved_part_guard import require_saved_drawing_properties
from _visibility import blank_reference_geometry
from ch_amplitude_bar_drawing_spec import SURFACE_FINISHES
from ch_amplitude_bar_notes import DRAWING_DIMENSIONS, DRAWING_NOTES, DRAWING_PRECISION
from ch_amplitude_bar_spec import (
    BAR_LENGTH,
    BOTTOM_NOTCH_DEPTH_BAND,
    BOTTOM_NOTCH_OFFSET,
    BOTTOM_NOTCH_WIDTH,
    BOTTOM_NOTCH_WIDTH_BAND,
    NOTCH_OFFSET_TOLERANCE_MM,
    TOP_NOTCH_HEIGHT,
    TOP_NOTCH_OFFSET,
    TOP_NOTCH_WIDTH,
    TOP_NOTCH_WIDTH_BAND,
    TOP_PIN_HOLE_DIA,
    UNIT,
)

import _telemetry

PART_NAME = "ch-amplitude-bar"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring

BAR_WIDTH = 0.25 * IN  # 6.35   DIMENSIONS.md ch15: annotated (high)
BAR_DEPTH = 0.25 * IN  # 6.35   DIMENSIONS.md ch15: legacy, square section (med)
# Centred notch widths from ch_amplitude_bar_spec (user ruling 2026-09-27,
# #1038): top .124 on the lever (ledges .063), foot .104 on the rocker strap
# (#3114, ledges .073).
BOTTOM_NOTCH_HEIGHT = 0.09375 * IN  # 2.381  DIMENSIONS.md ch15: legacy 3/32" (med)
# TOP_NOTCH_HEIGHT (.55) clears the lever's lower edge (ch_amplitude_bar_spec).
# Top pin hole: Ø.0779/.0775 (limits) reamed press hole for MHA-SH-VN-58;
# sketch cut because Hole Wizard has no reamed-size table.
TOP_PIN_DROP = 0.25 * IN  # 6.35  DIMENSIONS.md ch15: hole centre below bar top (derived)
THROUGH_CUT_DEPTH = 20.0  # mid-plane total; > the bar width


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (Tools > Equations). The mm suffix is required because
    # this is an inch document and bare numbers evaluate in inches. Each
    # NotchOffset is derived so the centred notches track BarWidth.
    set_global(adapter, "BarLength", f"{BAR_LENGTH}mm")
    set_global(adapter, "BarWidth", f"{BAR_WIDTH}mm")
    set_global(adapter, "BarDepth", f"{BAR_DEPTH}mm")
    set_global(adapter, "BottomNotchWidth", f"{BOTTOM_NOTCH_WIDTH}mm")
    set_global(adapter, "BottomNotchHeight", f"{BOTTOM_NOTCH_HEIGHT}mm")
    set_global(adapter, "TopNotchWidth", f"{TOP_NOTCH_WIDTH}mm")
    set_global(adapter, "TopNotchHeight", f"{TOP_NOTCH_HEIGHT}mm")
    # TopPinDrop is referenced by the top-pin bore axis equation
    # ('"BarLength" - "TopPinDrop"'). TopPinDia is the reamed press hole.
    set_global(adapter, "TopPinDrop", f"{TOP_PIN_DROP}mm")
    set_global(adapter, "TopPinDia", f"{TOP_PIN_HOLE_DIA}mm")
    set_global(
        adapter, "BottomNotchOffset", '("BarWidth" - "BottomNotchWidth") / 2'
    )
    set_global(adapter, "TopNotchOffset", '("BarWidth" - "TopNotchWidth") / 2')

    # Deferred dimension equations, applied in one batch after the model is
    # complete so every target resolves.
    drive_jobs: list[tuple[str, str]] = []

    profile = SketchDims()
    check("create_sketch profile", adapter.create_sketch("Front"))

    # Clockwise from the origin at the bottom-left corner.
    points = [
        (0.0, 0.0),
        (BOTTOM_NOTCH_OFFSET, 0.0),
        (BOTTOM_NOTCH_OFFSET, BOTTOM_NOTCH_HEIGHT),
        (BOTTOM_NOTCH_OFFSET + BOTTOM_NOTCH_WIDTH, BOTTOM_NOTCH_HEIGHT),
        (BOTTOM_NOTCH_OFFSET + BOTTOM_NOTCH_WIDTH, 0.0),
        (BAR_WIDTH, 0.0),
        (BAR_WIDTH, BAR_LENGTH),
        (BAR_WIDTH - TOP_NOTCH_OFFSET, BAR_LENGTH),
        (BAR_WIDTH - TOP_NOTCH_OFFSET, BAR_LENGTH - TOP_NOTCH_HEIGHT),
        (BAR_WIDTH - TOP_NOTCH_OFFSET - TOP_NOTCH_WIDTH, BAR_LENGTH - TOP_NOTCH_HEIGHT),
        (BAR_WIDTH - TOP_NOTCH_OFFSET - TOP_NOTCH_WIDTH, BAR_LENGTH),
        (0.0, BAR_LENGTH),
    ]
    lines = add_line_chain(adapter, points)

    horizontal = lines[0::2]  # even-index segments run along X
    vertical = lines[1::2]  # odd-index segments run along Y
    for ent in horizontal:
        check("constraint horizontal", adapter.add_sketch_constraint(ent, None, "horizontal"))
    for ent in vertical:
        check("constraint vertical", adapter.add_sketch_constraint(ent, None, "vertical"))

    # Ten driving dimensions in emission order (closure fixes the last two
    # segments). Repeated spans share globals so paired ledges and returns move
    # together.
    dims = [
        (lines[0], BOTTOM_NOTCH_OFFSET, "bottom-left ledge", "BottomLeftLedge", '"BottomNotchOffset"'),
        (lines[1], BOTTOM_NOTCH_HEIGHT, "bottom notch height", "BottomNotchHeight", '"BottomNotchHeight"'),
        (lines[2], BOTTOM_NOTCH_WIDTH, "bottom notch width", "BottomNotchWidth", '"BottomNotchWidth"'),
        (lines[3], BOTTOM_NOTCH_HEIGHT, "bottom notch return", "BottomNotchReturn", '"BottomNotchHeight"'),
        (lines[4], BOTTOM_NOTCH_OFFSET, "bottom-right ledge", "BottomRightLedge", '"BottomNotchOffset"'),
        (lines[5], BAR_LENGTH, "bar length", "BarLength", '"BarLength"'),
        (lines[6], TOP_NOTCH_OFFSET, "top-right ledge", "TopRightLedge", '"TopNotchOffset"'),
        (lines[7], TOP_NOTCH_HEIGHT, "top notch height", "TopNotchHeight", '"TopNotchHeight"'),
        (lines[8], TOP_NOTCH_WIDTH, "top notch width", "TopNotchWidth", '"TopNotchWidth"'),
        (lines[9], TOP_NOTCH_HEIGHT, "top notch return", "TopNotchReturn", '"TopNotchHeight"'),
    ]
    for ent, value, label, name, drive in dims:
        check(
            f"dimension {label} = {value:g}",
            adapter.add_sketch_dimension(ent, None, "linear", value),
        )
        profile.record(name, drive)

    # Anchor the first vertex at the origin to close the 24-DOF profile.
    check(
        "anchor profile corner",
        adapter.add_sketch_constraint(f"{lines[0]}.start", "origin", "coincident"),
    )
    ensure_fully_defined(adapter, "bar profile")
    check("exit_sketch profile", adapter.exit_sketch())
    # Rename the profile before extrusion absorbs it off the top-level tree.
    # The coincident origin anchor adds no display dim, so apply() matches the
    # 10 linear dims above.
    name_last_feature(adapter, "BarProfile")
    drive_jobs += profile.apply(adapter, "BarProfile")
    check(
        "extrude bar",
        adapter.create_extrusion(ExtrusionParameters(depth=BAR_DEPTH)),
    )
    name_last_feature(adapter, "Bar")
    # Drive the blind-extrude depth (D1@Bar) from BarDepth so GUI edits move
    # the solid together with the top-pin cut and mate axes.
    drive_jobs.append(("D1@Bar", '"BarDepth"'))

    # Reamed press hole through the top-slot cheeks; verify removed volume.
    res = adapter.get_mass_properties()
    vol_before = res.data.volume
    _telemetry.info(f"volume before top pin hole: {vol_before:.1f} mm^3")
    pin_y = BAR_LENGTH - TOP_PIN_DROP
    expected_removed = (
        math.pi * (TOP_PIN_HOLE_DIA / 2.0) ** 2 * (BAR_WIDTH - TOP_NOTCH_WIDTH)
    )
    # Right-plane sketch (bar x = 0 face; sketch x = -Z, y = Y). A construction
    # line along the top edge locates the hole and carries the square section
    # for the 4:1 right side view. Direct-to-DB prevents inferred relations.
    pin_hole = SketchDims()
    check("create_sketch top pin hole", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    try:
        top_edge = check(
            "top edge construction line",
            adapter.add_centerline(0.0, BAR_LENGTH, -BAR_DEPTH, BAR_LENGTH),
        )
        circle = check(
            "add_circle top pin hole",
            adapter.add_circle(-BAR_DEPTH / 2.0, pin_y, TOP_PIN_HOLE_DIA / 2.0),
        )
    finally:
        set_sketch_direct_db(adapter, False)
    check(
        "top edge horizontal",
        adapter.add_sketch_constraint(top_edge, None, "horizontal"),
    )
    anchor_point_to_origin(
        adapter, f"{top_edge}.start", 0.0, BAR_LENGTH, "top edge back end"
    )
    pin_hole.record("TopEdgeY", '"BarLength"')
    dimension_between(
        adapter,
        f"{top_edge}.start",
        f"{top_edge}.end",
        "horizontal_distance",
        BAR_DEPTH,
        "bar section",
    )
    pin_hole.record("BarSection", '"BarDepth"')
    anchor_point_to_point(
        adapter,
        f"{top_edge}.start",
        f"{circle}.center",
        -BAR_DEPTH / 2.0,
        -TOP_PIN_DROP,
        "top pin hole centre",
    )
    pin_hole.record("TopPinX", '"BarDepth" / 2')
    pin_hole.record("TopPinDrop", '"TopPinDrop"')
    check(
        "dimension top pin hole diameter",
        adapter.add_sketch_dimension(circle, None, "diameter", TOP_PIN_HOLE_DIA),
    )
    pin_hole.record("TopPinDia", '"TopPinDia"')
    ensure_fully_defined(adapter, "top pin hole sketch")
    check("exit_sketch top pin hole", adapter.exit_sketch())
    name_last_feature(adapter, "TopPinProfile")
    drive_jobs += pin_hole.apply(adapter, "TopPinProfile")
    check(
        "cut top pin hole",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=THROUGH_CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "TopPinHole")
    res = adapter.get_mass_properties()
    removed = vol_before - res.data.volume
    if abs(removed - expected_removed) >= 2.0:
        raise RuntimeError(
            f"top pin cut removed {removed:.1f} mm^3, expected"
            f" {expected_removed:.1f} — hole misplaced/resized or wrong side"
        )
    _telemetry.success(
        f"top pin hole removed {removed:.1f} mm^3 (analytic {expected_removed:.1f})"
    )
    vol_final = res.data.volume

    # Named axes parallel to the top-pin bore (local X): Axis1 at the top-pin
    # bore ((Top + pin_y) ∩ (Front + depth/2)), Axis2 at the foot (y = 0, ~802
    # mm lever arm for the assembly spin driver). Offset planes track the same
    # globals as the body and bore.
    name_bore_axis(
        adapter, "Top Plane", pin_y, "Front Plane", BAR_DEPTH / 2.0, "top pin bore",
        drive_a='"BarLength" - "TopPinDrop"', drive_b='"BarDepth" / 2',
        drive_jobs=drive_jobs,
    )
    name_bore_axis(
        adapter, "Top Plane", 0.0, "Front Plane", BAR_DEPTH / 2.0, "foot axis",
        drive_b='"BarDepth" / 2', drive_jobs=drive_jobs,
    )

    # Mid-width reference plane (x = BarWidth/2, parallel to Right). Placed
    # Ry(90) at z_mid + BarWidth/2 in the assembly, it lands on the channel
    # mid-plane z_mid for a coincident mate to the rocker/lever mid-plane.
    from solidworks_mcp.adapters.base import (
        CreatePlaneParameters,
        RenameFeatureParameters,
    )

    mid_plane = check(
        f"plane mid-width (Right + {BAR_WIDTH / 2.0:g})",
        adapter.create_plane(
            CreatePlaneParameters(
                mode="offset", base_plane="Right Plane", offset=BAR_WIDTH / 2.0
            )
        ),
    ).name
    check(
        "rename mid-width plane -> MidWidth",
        adapter.rename_feature(
            RenameFeatureParameters(old_name=mid_plane, new_name="MidWidth")
        ),
    )
    drive_jobs.append(('D1@MidWidth', '"BarWidth" / 2'))
    blank_reference_geometry(adapter, (("MidWidth", "PLANE"),))

    # Apply deferred equations after a full rebuild and confirm volume stays
    # unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven amplitude bar (equations neutral)", vol_final, 0.005 * vol_final
    )

    apply_material(adapter, MATERIAL)
    apply_color(adapter, BAR_STEEL)  # ch30 plates: see _appearance palette

    # Verify the two book-sourced dims on the built solid (ch. 15).
    bbox_extent_check(adapter, "bar width (annotated 6.35)", "x", BAR_WIDTH)
    # Use the Y bounding box rather than a view-dependent edge pick (which can
    # miss hidden back silhouettes); end notches do not alter overall Y extent.
    bbox_extent_check(
        adapter,
        "bar length (32 in less the keeper drop = 808.2932)",
        "y",
        BAR_LENGTH,
    )

    report_mass_properties(adapter)

    # Manufacturing drawing tolerances (bands in mm, displayed in UNIT/inches):
    # shallow-only foot notch depth (BOTTOM_NOTCH_DEPTH_BAND), wide-only notch
    # widths (#1038), and ledge centring.
    set_dimension_bilateral_tolerance(
        adapter,
        "BarProfile",
        "BottomNotchHeight",
        *deviations(BOTTOM_NOTCH_DEPTH_BAND),
        display_unit=UNIT,
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "BarProfile",
        "BottomNotchWidth",
        *deviations(BOTTOM_NOTCH_WIDTH_BAND),
        display_unit=UNIT,
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "BarProfile",
        "TopNotchWidth",
        *deviations(TOP_NOTCH_WIDTH_BAND),
        display_unit=UNIT,
    )
    set_dimension_symmetric_tolerance(
        adapter,
        "BarProfile",
        "BottomLeftLedge",
        NOTCH_OFFSET_TOLERANCE_MM,
        display_unit=UNIT,
    )
    set_dimension_symmetric_tolerance(
        adapter,
        "BarProfile",
        "TopRightLedge",
        NOTCH_OFFSET_TOLERANCE_MM,
        display_unit=UNIT,
    )
    # The reamed press hole prints the .0775 reamer's size and no band (owner
    # ruling 2026-11-24, fit audit question 3), in the top end's right side
    # view at the four places DRAWING_PRECISION gives TopPinDia: the pin is
    # its gauge (note 1).
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    # The foot notch floor roughness sits on the model as a plain annotation.
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(adapter, PART_NAME, {"Manufacturing Notes": DRAWING_NOTES})
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(
        adapter,
        ("Number", "Material Specification", "Finish", "Quantity", "Manufacturing Notes"),
    )
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

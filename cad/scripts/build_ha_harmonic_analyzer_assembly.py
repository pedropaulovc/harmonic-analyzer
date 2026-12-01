r"""Reproduction script: ha-harmonic-analyzer.SLDASM (top level, M6.5).

Assembles the seven machine subassemblies and the parked measuring stick. Every
machine subassembly is authored in machine coordinates (assembly origin = base
origin, Y up, base top y 50.8, channels along Z, output side -Z), so each is
inserted at the identity transform and fixed (M6.2-M6.4 fix-all strategy). The
measuring stick (ms-measuring-stick.SLDASM) is authored in its stop's own frame
and placed at the park transform below. Output splits by function into the
signal-flow chain summing -> magnifier -> pen plus paper-drive.

Cross-subassembly fits verified by the top-level interference check:

* Channel spring anchors (ch-channel.SLDASM) thread down into the 20 #6-32 taps
  in the summing-lever plate (sm-summing.SLDASM), eyes above the plate and
  trimmed shanks stopping 1/16 in above its underside (gated analytically by
  build_ch_channel_assembly._assert_spring_mount).
* Cut #10-24 plain hex bolts (sm-summing.SLDASM) pass the top-frame crossbar's
  O6.350 (letter E drill) clearance holes (fr-frame.SLDASM); under-head faces
  seat on SAE washers on the crossbar's faced top (36.50 above the finished
  underside). Each knife mount's dowel presses into an underside ream and sits
  in its O3.26 slip hole B short of the floor. Knife-mount top seats touch the
  underside face to face (gap 0, zero solid overlap). The casting's set screw
  grips the gooseneck post at the east-rail hub.
* Column clamps (magnifier + paper-drive) ride the Ø25.4 frame columns (25.6 bore).
* Pen-hanger (pn-pen.SLDASM) clamps the wheel-bar (mg-magnifier.SLDASM), coupled
  by the wheel rim -> pen-rod wire.
* Chain sprockets (drive-train crankshaft + paper-drive knob shaft) share the
  z -152.73 chain plane (_sprocket_seat_geometry.CHAIN_MID_Z).
* Rocker-arm connecting-rod rings (channel) ride the cam lobes integral to the
  drive-train's cylinder gears.
* Measuring stick (ms-measuring-stick.SLDASM, stop clamped at 2.0) parks on the
  base's green land (y 47.8) east of the deck, block above the land and
  thumbscrew up. The spare T18 transgear-removable rides inside paper-drive
  (flat sibling of its mounted T24) to avoid leaf-name collisions with the
  nested T12/T24 instances in drive-train and paper-drive.

For draw_ha_harmonic_analyzer_assembly.py (MHA-HA-00), this build authors the
hidden ``IntegrationSettings`` sketch (wheel-bar top above deck, pen stud head
below bar top) and the ``HA_EXPLODED`` view in Default and Default Simplified
(collapsed before save).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_ha_harmonic_analyzer_assembly.py
"""

from __future__ import annotations

from itertools import product
from pathlib import Path
import sys
from typing import Any

import fr_harmonic_base_spec
import ha_harmonic_analyzer_assembly_spec as spec
import ms_measuring_stick_assembly_spec as ms
from _check import check
from _assembly_contract import assembly_contract
from _document_units import apply_package_model_units
from _custom_properties import apply_custom_properties
from _paths import OUT_PNG, OUT_SLDASM
from _session import run_build
from _drawing_marks import DRAWN_BY, mark_dimensions_for_drawing
from _drawing_precision import apply_drawing_precision
from _feature_tree import name_last_feature
from _ha_harmonic_analyzer_explode import create_harmonic_analyzer_explode
from _sketch import (
    SketchDims,
    anchor_point_to_origin,
    blank_sketch,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _com import _early_bound
from _component_order import by_name
from _assembly import (
    activate_assembly_contract,
    _discard_copy_source,
    assembly_title_properties,
    assert_component_placed,
    assert_components_fully_defined,
    author_in_drawing_configurations,
    check_no_interference,
    remap_front_to_machine_front,
    save_assembly_and_images,
)
from _transforms import IDENTITY, euler_from_rows, rows_from_euler
from _ha_harmonic_analyzer_interference import ALLOWED_PAIRS
from _chain_mounts import mounted_wheels

import _telemetry

ASM_NAME = "ha-harmonic-analyzer"

SUBASSEMBLIES = (
    "fr-frame",
    "dt-drive-train",
    "ch-channel",
    "sm-summing",
    "mg-magnifier",
    "pn-pen",
    "pd-paper-drive",
)
if (*SUBASSEMBLIES, spec.MEASURING_STICK) != spec.BOM_ORDER:
    raise AssertionError("the drawing's BOM order is the insertion order")

# Measuring stick + clamped stop parked thumbscrew-up on the green land
# (owner ruling 2026-10-20). Its working frame has +Y up; X (along stick) maps
# to machine +Z and Z (toward cover) to -X, leaving the graduated face down.
# Centered in Z and placed in the land corridor between the deck's east edge
# and the east columns' inboard faces using the full assembly envelope.
MS_ROWS = [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]]
MS_EULER = euler_from_rows(MS_ROWS)
assert all(
    abs(a - b) < 1e-12
    for got, want in zip(rows_from_euler(MS_EULER), MS_ROWS, strict=True)
    for a, b in zip(got, want, strict=True)
), MS_EULER

LAND_TOP_Y = fr_harmonic_base_spec.GREEN_TOP  # the green land the stop rests on
STOP_LAND_GAP = 0.25  # block underside above the land (sliver margin)
PARK_WEST_LIMIT_X = -184.3  # east columns' inboard faces
PARK_EAST_LIMIT_X = -fr_harmonic_base_spec.DECK_HALF_X  # the deck's east edge
PARK_FRONT_LIMIT_Z = -118.0  # front rocker-support band (z <= -118)

# Transform all eight envelope corners so the park bounds stay valid under any rotation.
_MS_ROTATED_CORNERS = tuple(
    tuple(sum(point[i] * MS_ROWS[i][axis] for i in range(3)) for axis in range(3))
    for point in product(*zip(ms.EXTENT_MIN, ms.EXTENT_MAX, strict=True))
)
_MS_ROTATED_MIN = tuple(
    min(point[i] for point in _MS_ROTATED_CORNERS) for i in range(3)
)
_MS_ROTATED_MAX = tuple(
    max(point[i] for point in _MS_ROTATED_CORNERS) for i in range(3)
)
MS_POS = (
    (PARK_WEST_LIMIT_X + PARK_EAST_LIMIT_X - _MS_ROTATED_MIN[0] - _MS_ROTATED_MAX[0])
    / 2.0,
    LAND_TOP_Y + STOP_LAND_GAP - _MS_ROTATED_MIN[1],
    -(_MS_ROTATED_MIN[2] + _MS_ROTATED_MAX[2]) / 2.0,
)
MS_PARK_CORNERS = tuple(
    tuple(point[i] + MS_POS[i] for i in range(3)) for point in _MS_ROTATED_CORNERS
)
MS_WEST_X = min(point[0] for point in MS_PARK_CORNERS)
MS_EAST_X = max(point[0] for point in MS_PARK_CORNERS)
MS_FRONT_Z = min(point[2] for point in MS_PARK_CORNERS)
MS_BLOCK_BOTTOM_Y = min(point[1] for point in MS_PARK_CORNERS)
MS_HEAD_TOP_Y = MS_POS[1] + ms.THUMB_HEAD_FACE_Y
MS_STICK_BOTTOM_Y = MS_POS[1] + ms.STICK_BOTTOM_Y
assert MS_WEST_X > PARK_WEST_LIMIT_X, MS_WEST_X
assert MS_EAST_X < PARK_EAST_LIMIT_X, MS_EAST_X
assert MS_FRONT_Z > PARK_FRONT_LIMIT_Z, MS_FRONT_Z
assert abs(MS_BLOCK_BOTTOM_Y - LAND_TOP_Y - STOP_LAND_GAP) < 1e-9, MS_BLOCK_BOTTOM_Y
assert MS_HEAD_TOP_Y > MS_POS[1] + ms.THUMB_TIP_Y, MS_HEAD_TOP_Y
_telemetry.info(
    f"measuring stick parked screw-up: stop x {MS_WEST_X:.2f}..{MS_EAST_X:.2f}, "
    f"bar underside y {MS_STICK_BOTTOM_Y:.2f}, front z {MS_FRONT_Z:.2f}, "
    f"block bottom {MS_BLOCK_BOTTOM_Y:.2f}, land {LAND_TOP_Y}"
)


def _subassembly(name: str) -> str:
    path = (OUT_SLDASM / f"{name}.SLDASM").resolve()
    if not path.exists():
        raise RuntimeError(
            f"missing subassembly {path}; run build_{name.replace('-', '_')}_assembly.py first"
        )
    return str(path)


def _assert_ms_working_pose(adapter: Any, instance: str) -> None:
    """Check the nested screw's live root-frame axis after the final solve."""
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    component = _early_bound(assembly.GetComponentByName(instance), "IComponent2")
    if component is None:
        raise RuntimeError(f"{ASM_NAME}: missing measuring-stick instance {instance!r}")
    screws = [
        child
        for _, child in by_name(component.GetChildren())
        if Path(str(child.GetPathName())).stem == ms.THUMB_SCREW
    ]
    if len(screws) != 1:
        raise RuntimeError(
            f"{ASM_NAME}: expected one measuring-stick thumbscrew, got {len(screws)}"
        )
    # Transform2 is relative to the active assembly's root, including for
    # children of a subassembly (IComponent2::Transform2).
    transform = _early_bound(screws[0].Transform2, "IMathTransform")
    if transform is None:
        raise RuntimeError(f"{ASM_NAME}: missing measuring-stick thumbscrew transform")
    ms.assert_thumbscrew_up(
        tuple(float(value) for value in transform.ArrayData[:3]), label=ASM_NAME
    )


def _author_integration_settings(adapter: Any) -> None:
    """No solid/pose edits: one vertical construction line per setting, its
    low end anchored to the origin and its length the driving dimension the
    drawing imports (ha_harmonic_analyzer_assembly_spec.SETTING_LINES)."""
    dims = SketchDims()
    check("create integration settings sketch", adapter.create_sketch("Front"))
    for line_spec in spec.SETTING_LINES:
        label = line_spec.dimension
        # Direct to the database: inference would snap the line ends to the
        # component edges around them, or tie the two lines' common top.
        set_sketch_direct_db(adapter, True)
        line = check(
            f"{label} line",
            adapter.add_line(
                line_spec.x, line_spec.y_low, line_spec.x, line_spec.y_high
            ),
        )
        set_sketch_direct_db(adapter, False)
        segment = _early_bound(adapter._sketch_entities[line], "ISketchSegment")
        segment.ConstructionGeometry = True
        if not bool(segment.ConstructionGeometry):
            raise RuntimeError(f"{label} line is not construction")
        check(
            f"{label} vertical",
            adapter.add_sketch_constraint(line, None, "vertical"),
        )
        anchor_point_to_origin(
            adapter, f"{line}.start", line_spec.x, line_spec.y_low, f"{label} low end"
        )
        dims.record(f"{label}X")
        dims.record(f"{label}Y")
        dimension_between(
            adapter,
            f"{line}.start",
            f"{line}.end",
            "vertical_distance",
            line_spec.length,
            label,
        )
        dims.record(label)
    ensure_fully_defined(adapter, "integration settings")
    check("exit integration settings sketch", adapter.exit_sketch())
    name_last_feature(adapter, spec.SETTING_FEATURE)
    dims.apply(adapter, spec.SETTING_FEATURE)
    apply_drawing_precision(adapter, spec.DRAWING_PRECISION)
    mark_dimensions_for_drawing(
        adapter,
        spec.SETTING_FEATURE,
        set(spec.DRAWING_DIMENSIONS[spec.SETTING_FEATURE]),
    )
    blank_sketch(adapter, spec.SETTING_FEATURE)


def build(adapter) -> dict[str, str]:
    # Flip seeds + free-DOF contract: cad/config/assemblies/<ASM_NAME>.yaml.
    activate_assembly_contract(ASM_NAME)
    from solidworks_mcp.adapters.base import (
        ComponentRefParameters,
        InsertComponentParameters,
    )

    check("create_assembly", adapter.create_assembly())
    apply_package_model_units(adapter, assembly_contract(ASM_NAME).drawing_unit, label=ASM_NAME)

    for name in SUBASSEMBLIES:
        data = check(
            f"insert {name}.SLDASM",
            adapter.insert_component(
                InsertComponentParameters(
                    file_path=_subassembly(name),
                    position=[0.0, 0.0, 0.0],
                    rotation=[0.0, 0.0, 0.0],
                )
            ),
        )
        comp = data["name"]
        if not data.get("fixed"):
            check(
                f"fix {name}",
                adapter.fix_component(ComponentRefParameters(name=comp)),
            )
        assert_component_placed(adapter, comp, [0.0, 0.0, 0.0], IDENTITY)
    # Measuring stick and stop, fixed at their park transform (authored in the stop's frame).
    data = check(
        "insert ms-measuring-stick.SLDASM",
        adapter.insert_component(
            InsertComponentParameters(
                file_path=_subassembly("ms-measuring-stick"),
                position=list(MS_POS),
                rotation=MS_EULER,
            )
        ),
    )
    ms_component = data["name"]
    if not data.get("fixed"):
        check(
            "fix ms-measuring-stick",
            adapter.fix_component(ComponentRefParameters(name=ms_component)),
        )
    assert_component_placed(adapter, ms_component, list(MS_POS), MS_ROWS)

    assert_components_fully_defined(adapter)
    check_no_interference(
        adapter,
        allowed_pairs=ALLOWED_PAIRS,
        chain_mounts=mounted_wheels(),
    )
    _author_integration_settings(adapter)

    # Title-block identity for the top assembly drawing
    # (draw_ha_harmonic_analyzer_assembly.py): assembly_title_properties supplies
    # Title/Generator and the TOL_* general-tolerance cells finalize_drawing
    # hard-requires; material/finish defer to each released component drawing
    # because the top-level BOM has no material/finish columns.
    apply_custom_properties(
        adapter,
        {
            **assembly_title_properties(ASM_NAME),
            "Revision Description": "Initial release",
            "Material": "SEE COMPONENT DRAWINGS",
            "Material Specification": "SEE COMPONENT DRAWINGS",
            "Finish": "SEE COMPONENT DRAWINGS",
            "Quantity": "1",
            "Drawn By": DRAWN_BY,
        },
    )
    # Output side is -Z, so SolidWorks' native Front view shows the back.
    # Remap standard views so Front and the ShowNamedView2 gallery show the
    # machine front; geometry is unchanged.
    remap_front_to_machine_front(adapter)
    # Author explode in both drawing configurations (the 1:10 exploded view uses Default Simplified).
    author_in_drawing_configurations(
        adapter,
        ASM_NAME,
        lambda configuration: create_harmonic_analyzer_explode(adapter, configuration),
    )
    artefacts = save_assembly_and_images(
        adapter,
        ASM_NAME,
        solved_gates=lambda current: _assert_ms_working_pose(current, ms_component),
    )
    # save_assembly_and_images discards the dirty source after SaveAsCopy.
    # Reopen the saved copy to export the BOM, then discard without saving so
    # the shipped assembly stays table-free.
    asm_path = (OUT_SLDASM / f"{ASM_NAME}.SLDASM").resolve()
    check(f"reopen {ASM_NAME} for gallery/BOM", adapter.open_model(str(asm_path)))
    try:
        artefacts.update(export_gallery_and_bom(adapter))
    finally:
        _discard_copy_source(adapter)
    return artefacts


def export_gallery_and_bom(adapter) -> dict[str, str]:
    """Export the top-level parts-only BOM CSV.

    Factored out of :func:`build` so refresh_assembly.py updates the BOM after
    a subassembly change (codex review #6). The saved .SLDASM already carries
    the standard-view remap; the BOM export dirties the reopened doc, leaving
    the file on disk table-free."""
    artefacts: dict[str, str] = {}
    for stale in OUT_PNG.glob("eight-views-*.png"):
        stale.unlink()

    from solidworks_mcp.adapters.base import CreateBomParameters

    bom_path = (OUT_PNG.parent / "ha-harmonic-analyzer-bom.csv").resolve()
    data = check(
        "export_bom_csv",
        adapter.export_bom_csv(
            CreateBomParameters(bom_type="parts_only", file_path=str(bom_path))
        ),
    )
    _telemetry.info(f"BOM: {data['rows']} rows -> {data['file_path']}")
    artefacts["bom"] = str(bom_path)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

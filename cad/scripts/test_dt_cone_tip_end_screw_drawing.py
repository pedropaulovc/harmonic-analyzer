"""SolidWorks-free contracts for MHA-DT-39, the cone tip end screw."""

from __future__ import annotations


import pytest

import _config
import _mcmaster_91794a559 as stock
import cone_tip_cluster as tip
import dt_cone_tip_end_screw_spec as spec
from _drawing_registry import DRAWINGS_BY_NAME
from _inch_wall_limits import WALL_FLOOR_MM, WALL_TARGET_MM
from _machinist_review_mode import MachinistReviewMode

IN = 25.4


def test_registry_row_is_the_modified_mcmaster_screw() -> None:
    row = _config.parts(spec.PART_NAME)
    assert row["number"] == "MHA-DT-39"
    assert row["supplier"] == "McMaster-Carr"
    assert row["supplier_skus"] == [stock.SKU] == ["91794A559"]
    assert row["quantity"] == 1
    assert row["drawing_unit"] == spec.UNIT == "in"
    assert "drill the 1/16 pivot hole" in row["process"]
    assert "ream" not in row["process"]


def test_mates_are_named_by_their_registered_numbers() -> None:
    for stem, number in (
        ("dt-cone-tip-gear", spec.PIVOT_NUMBER),
        ("dt-cone-tip-bushing", spec.BUSHING_NUMBER),
        ("dt-cone-tip-block", spec.BLOCK_NUMBER),
    ):
        assert _config.parts(stem)["number"] == number


def test_head_and_thread_are_the_sourced_catalogue_sizes() -> None:
    assert "https://www.mcmaster.com/91794A559/" in stock.SOURCE
    assert "2026-11-20" in stock.SOURCE
    assert stock.THREAD == tip.ADJUSTER_THREAD == "1/4-28"
    assert stock.THREAD_CLASS == "2A"
    assert stock.HEAD_DIA == pytest.approx(0.414 * IN)
    assert stock.HEAD_H == pytest.approx(0.237 * IN)
    # Owner ruling 2026-11-20 (#2726): the 3/4 screw.
    assert stock.SHANK_LEN == pytest.approx(0.750 * IN)
    assert stock.SHANK_DIA == pytest.approx(0.250 * IN)
    assert stock.PITCH == pytest.approx(IN / 28.0)
    assert stock.FILLISTER_SIZE == (
        stock.SHANK_DIA,
        stock.SHANK_LEN,
        stock.HEAD_H,
        stock.HEAD_DIA,
        stock.PITCH,
    )
    assert "steelmasters.co.nz" in stock.THREAD_LIMITS_SOURCE
    assert stock.THREAD_MAJOR_MAX_MM == 0.2490 * IN
    assert stock.EXTERNAL_PITCH_DIA_MIN_MM == 0.2225 * IN
    # The derived minimum root lies under the table's UNR maximum.
    assert stock.THREAD_MINOR_MIN_MM < stock.THREAD_MINOR_UNR_MAX_MM


def test_hole_is_the_tip_cluster_contract() -> None:
    # Owner ruling 2026-11-24, fit audit question 11: drilled, its DRILLED
    # HOLES row the analysis band; owner direction 2026-11-28: the 1/16 drill,
    # one size under the former #52 with the .001 smaller pivot.
    assert spec.END_HOLE_DRILL == tip.END_HOLE_DRILL == "1/16"
    assert spec.END_HOLE_DIA == pytest.approx(0.0625 * IN)
    assert spec.END_HOLE_BAND == pytest.approx((0.004 * IN, 0.0))
    assert spec.END_HOLE_DEPTH == pytest.approx(0.12 * IN)
    # The pivot turns on the spigot's band (#2469, #2530).
    assert spec.PIVOT_CLEARANCE[0] / IN == pytest.approx(0.0013)
    assert spec.PIVOT_CLEARANCE[1] / IN == pytest.approx(0.0063)


def test_hole_wall_to_the_thread_root_is_the_declared_minor() -> None:
    minor_min = (0.2225 - 0.649519 / 28.0) * IN
    hole_max = (0.0625 + 0.004) * IN
    # The shop table's runout row: .001 TIR, .0005 radial.
    assert spec.END_HOLE_POSITION_MM == pytest.approx(0.0005 * IN)
    assert spec.END_HOLE_WALL_WORST == pytest.approx(
        (minor_min - hole_max) / 2.0 - spec.END_HOLE_POSITION_MM
    )
    assert WALL_FLOOR_MM <= spec.END_HOLE_WALL_WORST < WALL_TARGET_MM
    assert spec.END_HOLE_WALL_PRINTED_IN == 0.065
    from machinist_exceptions import load_exceptions

    (row,) = load_exceptions(_config.CONFIG_DIR, spec.PART_NAME, "part")
    assert row.id == "RV-01" and row.kind == "minor"
    # The exception quotes the wall row the callout prints.
    assert spec.END_HOLE_CALLOUT.splitlines()[-1] == "WALL .065 MIN"
    assert row.where.endswith(": WALL .065 MIN")
    assert "owner ruling 2026-11-24, fit audit question 11" in row.reason.lower()
    assert row.reason.startswith("Owner ruling 2026-11-09 via PR #1992")
    assert "pull/1992" in row.reason


def test_pivot_never_bottoms_and_always_runs_in_the_hole() -> None:
    assert spec.PIVOT_FLOOR_AIR_MIN > 0.0
    assert spec.PIVOT_ENGAGEMENT_MIN > 0.0
    assert spec.PIVOT_PROUD_MIN < spec.PIVOT_PROUD_MAX


def test_hole_callout_is_process_depth_then_two_lines_of_words() -> None:
    # Rules 12 and 26 (PR 2 r7 machinist review): under the imported
    # untoleranced diameter, the drill and the model's depth at its places;
    # rule 7: at most two lines of words. The pivot's fit is flag note 3: on
    # one row it is wider than the room beside the end view (machinist
    # review r1, farm run 20261124T110807008Z).
    assert spec.END_HOLE_DEPTH_TEXT == ".12"
    assert spec.END_HOLE_CALLOUT.splitlines() == [
        "1/16 DRILL <HOLE-DEPTH> .12",
        "SEE NOTE 3",
        "WALL .065 MIN",
    ]
    # Rule 4 form 1 (Codjiflo 3547-1): MHA-DT-37's pivot band is set by its
    # bond in the reamed MHA-DT-38 bushing, so the note names the mate and
    # its running fit in the hole as drilled, not a pivot turned to it.
    assert spec.STOCK_NOTE.splitlines()[-1] == (
        "3. MHA-DT-37 PIVOT RUNS IN THE HOLE AS DRILLED."
    )
    assert "TURNED TO" not in spec.STOCK_NOTE
    assert spec.PIVOT_CLEARANCE[0] > 0.0
    assert "91794A559" in spec.STOCK_NOTE
    # Rule 2: the material lives in the title block only.
    assert "STAINLESS" not in spec.STOCK_NOTE


def test_builder_cuts_one_drilled_hole() -> None:
    import math

    import build_dt_cone_tip_end_screw as build
    from _drill_point_cut import drill_point_volume
    from _hole_spec import DRILL_POINT_H

    assert build.SPEC.skus == (stock.SKU,)
    cyl = math.pi / 4.0 * spec.END_HOLE_DIA**2 * spec.END_HOLE_DEPTH
    point = drill_point_volume(spec.END_HOLE_DIA / 2.0)
    assert build.V_HOLE_CYL == pytest.approx(cyl)
    assert build.V_HOLE_POINT == pytest.approx(point)
    assert build.V_HOLE == pytest.approx(cyl + point)
    # Worst-case total depth (deepest full-dia cut + largest 118-deg drill
    # point) leaves over 0.60 in of solid shank short of the under-head face.
    worst_point_h = (spec.END_HOLE_DIA_MAX / 2.0) * DRILL_POINT_H
    worst_total_depth = spec.END_HOLE_DEPTH + spec.END_HOLE_DEPTH_BAND + worst_point_h
    assert stock.SHANK_LEN - worst_total_depth > WALL_TARGET_MM
    # Cylinder sketch owns the diameter, cut owns full-diameter depth; the
    # revolved 118-deg point carries no drawing dimensions.
    assert spec.DRAWING_DIMENSIONS == {
        spec.HOLE_FEATURE: {"EndHoleDia"},
        spec.HOLE_CUT: {"EndHoleDepth"},
    }
    assert spec.DRAWING_PRECISION_BY_NAME == {"EndHoleDia": 4, "EndHoleDepth": 2}


def test_section_cutting_plane_line_is_drawn_whole() -> None:
    import ast
    import inspect

    import draw_dt_cone_tip_end_screw as drawing

    tree = ast.parse(inspect.getsource(drawing.build))
    calls = [
        node.func.id
        for node in sorted(
            (
                node
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            ),
            key=lambda node: (node.lineno, node.col_offset),
        )
    ]
    assert "_set_connected_section_lines" in calls
    assert calls.index("_set_connected_section_lines") < calls.index(
        "create_section_view"
    )


def test_sheet_is_registered_and_enforced() -> None:
    import draw_dt_cone_tip_end_screw as drawing

    sheet = DRAWINGS_BY_NAME["dt_cone_tip_end_screw"]
    assert drawing.SPEC is sheet
    assert sheet.script.is_file()
    assert sheet.source_kind == "part"
    assert sheet.artifact_stem == spec.PART_NAME
    assert drawing.MACHINIST_REVIEW is MachinistReviewMode.ENFORCE
    # The end view, facing the hole's rim, imports its diameter; the depth
    # rides the callout (r8: a native cut-extrude callout printed two places).
    assert set(drawing.END_KEEP) == {"EndHoleDia"}
    assert drawing.DIMENSION_CALLOUTS == {"EndHoleDia": spec.END_HOLE_CALLOUT}


def test_hole_callout_stands_clear_of_the_end_view_and_inside_the_frame() -> None:
    import draw_dt_cone_tip_end_screw as drawing

    # The block stands left of the end view at mid height about END_KEEP: its
    # widest row stays inside the frame (0.0124) and short of the head's
    # outline (~2.48 mm a character, r7).
    x, _y = drawing.END_KEEP["EndHoleDia"]
    assert x - drawing.CALLOUT_HALF_WIDTH > 0.0124
    assert (
        x + drawing.CALLOUT_HALF_WIDTH < drawing.END_CENTER[0] - drawing.HEAD_R - 0.005
    )
    rows = spec.END_HOLE_CALLOUT.replace("<HOLE-DEPTH>", "\u21a7").splitlines()
    assert max(len(row) for row in rows) * 0.00248 <= 2 * drawing.CALLOUT_HALF_WIDTH

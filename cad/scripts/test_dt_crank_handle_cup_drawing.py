"""Offline contracts for MHA-DT-40, the crank handle's end cup, and its drawing."""

from __future__ import annotations

from pathlib import Path

import pytest

import _config
import build_dt_crank_handle_cup as part
import dt_crank_handle_cup_notes as notes
import dt_crank_handle_cup_spec as spec
import draw_dt_crank_handle_cup as drawing
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS
from _drawing_registry import DRAWINGS_BY_NAME

IN = 25.4


def test_required_drawing_paths_and_registry_entry() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-crank-handle-cup.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-crank-handle-cup.pdf")
    assert DRAWINGS_BY_NAME["dt_crank_handle_cup"].script == Path(drawing.__file__).resolve()
    assert "draw_dt_crank_handle_cup.py" in PRECISION_MIGRATED_DRAWINGS


def test_part_and_drawing_share_the_marked_dimension_contract() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.SECTION_KEEP) == marked
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked
    assert part.DRAWING_DIMENSIONS is spec.DRAWING_DIMENSIONS


def test_cup_per_the_end_cup_ruling() -> None:
    # Owner ruling 2026-12-20 (#4694) and the coordinator's sizes: OD .410,
    # bore .345 to .175 deep, .245 long, the #15 floor hole, R.012 MAX corner.
    assert spec.OUTER_DIA == pytest.approx(0.410 * IN)
    assert spec.BORE_DIA == pytest.approx(0.345 * IN)
    assert spec.DEPTH == pytest.approx(0.175 * IN)
    assert spec.LENGTH == pytest.approx(0.245 * IN)
    assert spec.FLOOR_HOLE_DRILL == "#15"
    assert spec.FLOOR_HOLE_DIA == pytest.approx(0.180 * IN)
    assert spec.INSIDE_CORNER_R_MAX == pytest.approx(0.012 * IN)
    assert spec.FLOOR_MIN == pytest.approx(0.060 * IN)
    assert spec.WALL_MIN == pytest.approx(0.0255 * IN)


def test_volume_counts_the_floor_round() -> None:
    import math

    r = spec.INSIDE_CORNER_R_MAX
    plain = math.pi * (
        (spec.OUTER_DIA / 2) ** 2 * spec.LENGTH
        - (spec.BORE_DIA / 2) ** 2 * spec.DEPTH
        - (spec.FLOOR_HOLE_DIA / 2) ** 2 * spec.FLOOR_THICKNESS
    )
    fill = part.V_CUP - plain
    assert 0.0 < fill < 2.0 * math.pi * (spec.BORE_DIA / 2) * r**2


def test_callouts_name_the_drill_the_mates_and_the_end_play() -> None:
    assert notes.FLOOR_HOLE_CALLOUT == "#15 DRILL THRU\nFLOOR SIDE\nBREAK .005 MAX"
    assert notes.DEPTH_CALLOUT == "SETS END PLAY ON MHA-DT-32"
    assert notes.OUTER_DIA_CALLOUT == "EPOXIED IN MHA-DT-08\n.000-.020 CLEARANCE"
    assert notes.LENGTH_CALLOUT == "FLOOR\n.060 MIN"
    assert notes.BORE_CALLOUT == "CLEARS MHA-DT-32 HEAD"
    assert notes.DRAWING_NOTES == ""


def test_registry_row_and_wall_exception() -> None:
    row = _config.parts("dt-crank-handle-cup")
    assert row["number"] == "MHA-DT-40"
    assert row["drawing_unit"] == "in"
    assert part.MATERIAL == "Plain Carbon Steel"
    from machinist_exceptions import load_exceptions

    (wall,) = load_exceptions(_config.CONFIG_DIR, "dt-crank-handle-cup", "part")
    assert "wall" in wall.where


def test_sheet_keeps_stay_inside_the_border_off_the_title_block() -> None:
    for name, (x, y) in drawing.SECTION_KEEP.items():
        assert 0.0127 < x < 0.4191 and 0.0127 < y < 0.2667, name
        assert not (x > 0.2159 and y < 0.0651 + 0.005), name
    assert drawing.SECTION_KEEP["OuterDia"][0] < drawing.BOTTOM_X
    for name in ("BoreDia", "FloorHoleDia"):
        assert drawing.SECTION_KEEP[name][0] > drawing.RIM_X, name

"""Offline contracts for MHA-DT-34, the crank handle ring, and its drawing."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import _config
import build_dt_crank_handle_ferrule as part
import dt_crank_handle_ferrule_notes as notes
import dt_crank_handle_ferrule_spec as spec
import draw_dt_crank_handle_ferrule as drawing
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import drilled_oversize_mm, printed_band_mm
from _drawing_registry import DRAWINGS_BY_NAME

IN = 25.4


def test_required_drawing_paths_and_registry_entry() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-crank-handle-ferrule.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-crank-handle-ferrule.pdf")
    assert drawing.PNG.as_posix().endswith("/png/dt-crank-handle-ferrule_drawing.png")
    assert (
        DRAWINGS_BY_NAME["dt_crank_handle_ferrule"].script
        == Path(drawing.__file__).resolve()
    )
    assert "draw_dt_crank_handle_ferrule.py" in PRECISION_MIGRATED_DRAWINGS


def test_part_and_drawing_share_the_marked_dimension_contract() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.SECTION_KEEP) == marked == {"OuterDia", "BoreDia", "Length"}
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked


def test_loose_ring_per_the_simplified_handle_ruling() -> None:
    # Owner ruling 2026-12-02 (Q40 B): a loose brass ring Ø.500 x .280 with a
    # 3/16 hole, the thrust washer; no bond, no skim, one configuration.
    assert spec.OUTER_DIA == spec.STOCK_DIA == pytest.approx(0.500 * IN)
    assert spec.LENGTH == pytest.approx(0.280 * IN)
    assert spec.DRAWING_PRECISION_BY_NAME["Length"] == spec.LENGTH_PLACES == 3
    assert spec.BORE_DRILL == "3/16"
    assert spec.BORE_DIA == pytest.approx(0.1875 * IN)
    assert (spec.BORE_DIA_MIN, spec.BORE_DIA_MAX) == pytest.approx(
        (spec.BORE_DIA, spec.BORE_DIA + drilled_oversize_mm(unit=spec.UNIT))
    )
    assert spec.DRAWING_PRECISION_BY_NAME["BoreDia"] == 4
    for gone in ("INSTALLED_CONFIG", "INSTALLED_OUTER_DIA", "TENON_GLUE_LINE"):
        assert not hasattr(spec, gone), gone
    assert not hasattr(part, "V_INSTALLED")
    assert part.V_FERRULE == pytest.approx(
        math.pi * ((spec.STOCK_DIA / 2.0) ** 2 - (spec.BORE_DIA / 2.0) ** 2) * spec.LENGTH
    )
    assert part.MATERIAL == "Brass"
    assert model_toleranced_dimensions(part) == {}


def test_od_is_stock_and_the_wall_meets_the_target() -> None:
    assert spec.STOCK_FRACTION_DENOMINATOR == 16
    assert spec.REFERENCE_DIMENSIONS == {"OuterDia"}
    assert spec.WALL_WORST == pytest.approx((spec.STOCK_DIA_MIN - spec.BORE_DIA_MAX) / 2.0)
    assert spec.WALL_WORST >= WALL_TARGET_MM


def test_callouts_name_the_drill_the_stock_and_the_end_play() -> None:
    assert notes.BORE_CALLOUT == "3/16 DRILL THRU"
    assert notes.OUTER_DIA_CALLOUT == "ROD AS SUPPLIED"
    assert notes.LENGTH_CALLOUT == "SETS END PLAY ON MHA-DT-32"
    assert notes.SCREW_NUMBER == _config.parts("dt-crank-handle-pivot-screw")["number"]
    assert not hasattr(notes, "SHEET_NOTES")
    assert notes.DRAWING_NOTES == ""


def test_registry_row_is_the_title_block_source() -> None:
    row = _config.parts("dt-crank-handle-ferrule")
    assert row["number"] == "MHA-DT-34"
    assert row["title"] == "Crank Handle Ferrule"
    assert row["description"] == "CRANK HANDLE FERRULE"
    assert "1/2 in" in row["material"]
    assert len(str(row["material"])) <= 36
    assert int(row["quantity"]) == 1
    from machinist_exceptions import load_exceptions

    assert load_exceptions(_config.CONFIG_DIR, "dt-crank-handle-ferrule", "part") == ()


def _block(name: str, value: str, callout: str) -> tuple[float, float, float, float]:
    """Value plus callout rows (5.55 pitch, ~2.75 per character), centred on
    the keep point: (left, right, bottom, top)."""
    x, y = drawing.SECTION_KEEP[name]
    rows = [value, *callout.splitlines()]
    half_width = max(len(row) for row in rows) * 0.00275 / 2.0
    half_height = len(rows) * 0.00555 / 2.0
    return x - half_width, x + half_width, y - half_height, y + half_height


def test_sheet_layout_keeps_annotations_inside_the_field() -> None:
    for x, y in (
        *drawing.SECTION_KEEP.values(),
        drawing.ISO_NOTE_POS,
        drawing.CAPTION_XY,
    ):
        assert 0.012 < x < 0.420
        assert 0.012 < y < 0.267
        assert not (x > 0.216 and y < 0.070)
    section_left = drawing.SECTION_CENTER[0] - drawing.HALF_LENGTH
    bore_top_y = drawing.SECTION_CENTER[1] + spec.BORE_DIA * drawing.VIEW_SCALE[0] / 2000.0
    bore_bottom_y = 2.0 * drawing.SECTION_CENTER[1] - bore_top_y
    # The hole's block stands between its extension lines, right of the nose
    # face and clear of the isometric note.
    left, right, bottom, top = _block("BoreDia", "Ø.1875", notes.BORE_CALLOUT)
    assert left >= drawing.NOSE_FACE_X + 0.003
    assert bottom >= bore_bottom_y + 0.003
    assert top <= bore_top_y - 0.003
    assert right <= drawing.ISO_NOTE_POS[0] - 0.003
    # The OD's block stands between its extension lines, left of the section
    # and right of the end view.
    left, right, bottom, top = _block("OuterDia", "(Ø1/2)", notes.OUTER_DIA_CALLOUT)
    assert right <= section_left - 0.003
    assert left >= drawing.END_CENTER[0] + drawing.OUTER_R + 0.003
    assert bottom >= drawing.SECTION_CENTER[1] - drawing.OUTER_R + 0.003
    assert top <= drawing.SECTION_CENTER[1] + drawing.OUTER_R - 0.003
    # The length's function line stands above its value, clear of the top
    # border.
    assert drawing.SECTION_KEEP["Length"][1] + 2 * 0.00555 < 0.267
    assert printed_band_mm(3, unit=spec.UNIT) == pytest.approx(0.005 * IN)

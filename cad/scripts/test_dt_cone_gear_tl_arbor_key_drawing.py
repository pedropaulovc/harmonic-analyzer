"""Offline contracts for the keyed arbor's key (MHA-DT-03-TL-06)."""

from __future__ import annotations

import sys

import pytest

import _buildgraph as bg
import _config
import build_dt_cone_gear_tl_arbor_key as part
import cone_land_key
import draw_dt_cone_gear_tl_arbor_key as drawing
import dt_cone_gear_tl_arbor_key_spec as spec
import dt_cone_gear_tl_keyed_arbor_spec as arbor
from _drawing_registry import DRAWINGS_BY_NAME
from _fastener_catalog import FASTENERS
from _machinist_review_mode import MachinistReviewMode
from _printed_tolerance import printed_band_mm

INCH = 25.4
XX = printed_band_mm(2, unit="in")


def test_registry_row_is_a_made_tooling_part_in_inch() -> None:
    row = _config.parts(spec.PART_NAME)
    assert row["number"] == spec.PART_NUMBER == "MHA-DT-03-TL-06"
    assert row["drawing_unit"] == spec.UNIT == "in"
    assert int(row["quantity"]) == 1
    assert row["process"] != "purchased"
    assert "supplier_skus" not in row
    assert spec.PART_NAME not in FASTENERS
    entry = DRAWINGS_BY_NAME["dt_cone_gear_tl_arbor_key"]
    assert entry.artifact_stem == spec.PART_NAME == part.PART_NAME
    assert entry.source_kind == "part"
    assert drawing.MACHINIST_REVIEW is MachinistReviewMode.ENFORCE
    stem = "dt_cone_gear_tl_arbor_key"
    assert bg.is_shop_fixture(stem)
    assert stem in bg.references_of("dt_cone_gear_tl_arbor")
    for machine in bg.MACHINE_ASSEMBLIES:
        assert stem not in bg.references_of(machine)


def test_section_is_the_machine_keys_stock_the_blanks_keyways_fit() -> None:
    assert (spec.SIZE, spec.SIZE_BAND) == (
        cone_land_key.KEY_SIZE_MM,
        cone_land_key.KEY_STOCK_BAND,
    )
    assert spec.SIZE == pytest.approx(INCH / 16.0)
    assert spec.SIZE_BAND[1] < spec.SIZE_BAND[0] == 0.0
    assert spec.STOCK_FRACTION_DIMENSIONS == {
        "KeyWidth": spec.SIZE,
        "KeyHeight": spec.SIZE,
    }


def test_the_cut_length_lies_on_the_seat_and_under_every_blank() -> None:
    assert spec.LENGTH_PLACES == 2
    assert spec.LENGTH / INCH == pytest.approx(round(spec.LENGTH / INCH, 2), abs=1e-9)
    near = arbor.KEY_END_SET - XX
    far = arbor.KEY_END_SET + XX + spec.LENGTH + XX
    assert near > 0.0
    # The seat's end and the shoulder are both stations from the grip's end.
    assert far <= arbor.SEAT_LENGTH - 2.0 * XX + 1e-9
    assert far < min(blank.face[0] for blank in arbor.KEYED_GEARS)
    assert spec.LENGTH - XX >= spec.SIZE


def test_the_key_sits_on_the_keyseat_floor_in_the_arbor_frame() -> None:
    assert spec.FLOOR_OFFSET_MM == pytest.approx(arbor.KEYSEAT_S - arbor.SEAT_DIA / 2.0)
    assert spec.END_Z_MM == pytest.approx(arbor.SHOULDER_Z + arbor.KEY_END_SET)
    # More than half its height stays in the keyseat at the seat's edge.
    assert arbor.KEYSEAT_EDGE_DEPTH_MIN > spec.SIZE / 2.0


def test_the_bottom_chamfers_clear_the_keyseats_floor_corners() -> None:
    """Owner ruling 2026-11-29 (keyseat option A): the key's bottom long
    edges .010 X 45° at the title block's .XXX, whose smallest leg passes the
    keyseat's R.004 MAX floor corners by the shop's .001 (a 45° chamfer of
    leg c clears radius R when c >= R)."""
    assert spec.BOTTOM_CHAMFER == pytest.approx(0.010 * INCH)
    assert spec.BOTTOM_CHAMFER_PLACES == 3
    assert spec.BOTTOM_CHAMFER_MIN == pytest.approx(0.005 * INCH)
    assert arbor.KEYSEAT_CORNER_R == pytest.approx(0.004 * INCH)
    assert spec.BOTTOM_CHAMFER_MIN - arbor.KEYSEAT_CORNER_R >= 0.001 * INCH - 1e-9
    assert spec.KEY_WALL_BEARING_MIN >= 0.001 * INCH
    assert spec.DRAWING_PRECISION_BY_NAME["KeyChamfer"] == 3
    assert (spec.BOTTOM_CHAMFER_COUNT, spec.BOTTOM_CHAMFER_SUFFIX) == ("2X", " X 45°")
    assert spec.BOTTOM_CHAMFER_CLEARS == "CLEARS TL-03\nKEYSEAT CORNERS"
    assert part.__doc__ and "chamfer" in part.__doc__


def test_the_sheet_marks_every_dimension_once() -> None:
    marked = {name for names in spec.DRAWING_DIMENSIONS.values() for name in names}
    kept = set(drawing.FRONT_KEEP) | set(drawing.RIGHT_KEEP)
    assert kept == marked
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked
    assert len(spec.DRAWING_NOTES.splitlines()) <= 4


def test_material_stays_in_title_block_and_note_states_stock_allowance_only() -> None:
    """Rules 2 and 7: the undersized key-stock description lives in the title
    block's MATERIAL cell alone; the general note states only the stock
    allowance without restating the material or using process wording."""
    row = _config.parts(spec.PART_NAME)
    material_title = str(row["material_title"])
    assert "undersized" in material_title.lower()
    assert "key stock" in material_title.lower()
    assert spec.DRAWING_NOTES == "WIDTH AND HEIGHT AS SUPPLIED."
    note_upper = spec.DRAWING_NOTES.upper()
    for forbidden in ("CUT FROM", "KEY STOCK", "CARBON", "STEEL", "UNDERSIZED", "1/16"):
        assert forbidden not in note_upper


def test_the_isometric_stands_clear_of_the_note_and_the_title_block() -> None:
    """The note's text (about .0026 m a character at the sheet's note
    height) ends short of the isometric's widest reach, and the view
    stays above the title block and inside the border."""
    scale = drawing.VIEW_SCALE[0] / drawing.VIEW_SCALE[1]
    # Half the view's widest extent: its length plus two section sides.
    reach = (spec.LENGTH + 2.0 * spec.SIZE) * scale / 2000.0
    iso_x, iso_y = drawing.ISO_CENTER
    longest = max(len(line) for line in spec.DRAWING_NOTES.splitlines())
    note_right = drawing.NOTES_XY[0] + longest * 0.0026
    assert note_right < iso_x - reach
    title_top, title_left, border_right = 0.069, 0.216, 0.4191
    assert iso_y - reach > title_top or iso_x + reach < title_left
    assert iso_x + reach < border_right
    # The isometric clears the side view above it.
    side_bottom = drawing.RIGHT_CENTER[1] - drawing.HALF_SIZE - 0.012
    assert iso_y + reach < side_bottom or iso_x - reach > (
        drawing.RIGHT_CENTER[0] + drawing.HALF_LENGTH
    )


def test_the_orthographic_views_project_the_chamfered_face_in_third_angle() -> None:
    """In *Back (model -Z) the chamfered x = 0 bottom face sits on the end
    view's right side; its ASME third-angle right-side projection is *Left
    (model -X), which faces x = 0 directly so both longitudinal chamfer edges
    render in solid lines across the full cut length."""
    assert drawing.END_VIEW_ORIENTATION == "*Back"
    assert drawing.SIDE_VIEW_ORIENTATION == "*Left"
    assert drawing.FRONT_CENTER[1] == pytest.approx(drawing.RIGHT_CENTER[1])
    assert drawing.FRONT_CENTER[0] < drawing.RIGHT_CENTER[0]

    front_left = drawing.FRONT_CENTER[0] - drawing.HALF_SIZE
    front_right = drawing.FRONT_CENTER[0] + drawing.HALF_SIZE
    side_left = drawing.RIGHT_CENTER[0] - drawing.HALF_LENGTH
    width_x, _ = drawing.FRONT_KEEP["KeyWidth"]
    chamfer_x, _ = drawing.FRONT_KEEP["KeyChamfer"]
    chamfer_half_width = 0.0205  # longest callout line is ~41 mm wide
    assert 0.020 < width_x < front_left
    assert chamfer_x - chamfer_half_width > front_right + 0.002
    assert chamfer_x + chamfer_half_width < side_left - 0.010


def test_the_cli_takes_its_own_stem(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["draw", spec.PART_NAME])
    assert drawing._parse_args().part == spec.PART_NAME

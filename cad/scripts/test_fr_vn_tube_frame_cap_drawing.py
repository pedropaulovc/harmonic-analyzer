"""Offline contracts for the MHA-FR-VN-54 frame tube cap (McMaster 9275K141)."""

from __future__ import annotations

import pytest

import _config
import _purchased_fastener_drawing as purchased
import build_fr_vn_tube_frame_cap as part
import draw_fr_vn_tube_frame_cap as drawing
import fr_vn_tube_frame_cap_spec as spec
from _appearance import POLISHED_STEEL
from _fastener_catalog import FASTENERS
from _test_stock_recipes import discovered_recipes
from diagnostics import diag_build_9275K141 as recipe

STEM = "fr-vn-tube-frame-cap"


def test_catalogue_row_is_the_verified_steel_metal_round_cap() -> None:
    row = _config.parts(STEM)
    stock = FASTENERS[STEM]
    assert part.SPEC is stock
    assert stock.skus == tuple(row["supplier_skus"]) == ("9275K141",)
    assert stock.supplier == row["supplier"] == "McMaster-Carr"
    assert stock.stock_name == row["stock_name"] == "Metal Round Cap"
    assert stock.material == row["material"] == part.MATERIAL == "Plain Carbon Steel"
    assert row["material_specification"] == "Steel, McMaster-Carr 9275K141"
    assert row["number"] == "MHA-FR-VN-54"
    assert int(row["quantity"]) == 4
    assert row["process"] == "purchased"
    metadata = discovered_recipes()["9275K141"]
    assert metadata.module == recipe.__name__
    assert getattr(recipe, metadata.callable_name) is recipe.build_9275K141
    assert metadata.threaded is False


def test_builder_sets_polished_steel_colour(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the steel cap silver instead of SolidWorks' dark default steel."""
    captured: dict[str, object] = {}
    adapter = object()
    outputs = {"sldprt": "stock-part"}

    def capture_stock(actual_adapter, **kwargs):
        assert actual_adapter is adapter
        captured.update(kwargs)
        return outputs

    monkeypatch.setattr(part, "build_stock_fastener", capture_stock)
    assert part.build(adapter) is outputs
    assert captured["part_name"] == STEM
    components = captured["components"]
    assert len(components) == 1
    assert components[0].sku == "9275K141"
    assert components[0].author is recipe.build_9275K141
    assert captured["material"] == "Plain Carbon Steel"
    assert captured["color"] == POLISHED_STEEL
    assert "save_threaded_part" not in captured


def test_drawing_item_and_supplier_data_match_steel_metal_round_cap() -> None:
    tube_number = _config.parts("fr-tube-frame")["number"]
    checked_item = purchased.check_item(drawing.ITEM, label=STEM)
    assert "METAL ROUND CAP" in checked_item
    assert tube_number in checked_item

    lines = purchased._supplier_data_lines(drawing.SUPPLIER_DATA, label=STEM)
    assert lines[0] == purchased.SUPPLIER_DATA_HEADING
    assert len(drawing.SUPPLIER_DATA) == 2
    assert "WALL (.025)" in drawing.SUPPLIER_DATA[0]
    assert f"BODY OD (Ø{spec.OUTER_DIAMETER / 25.4:.3f})" in drawing.SUPPLIER_DATA[0]
    assert f"FLARED SKIRT OD (Ø{spec.MAX_OUTER_DIAMETER / 25.4:.3f})" in drawing.SUPPLIER_DATA[0]
    assert "OVERALL HT (.744)" in drawing.SUPPLIER_DATA[1]
    assert f"FLARED MOUTH ID (Ø{spec.MOUTH_INNER_DIAMETER / 25.4:.3f})" in drawing.SUPPLIER_DATA[1]

    caption_y = purchased.view_band_bottom("", label=STEM, supplier_data=drawing.SUPPLIER_DATA)
    assert caption_y > purchased._LOWEST_CAPTION_Y


def test_drawing_passes_supplier_data_to_purchased_helper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    adapter = object()
    outputs = {"pdf": "cap.pdf"}

    def capture_draw(actual_adapter, spec_arg, **kwargs):
        assert actual_adapter is adapter
        assert spec_arg is drawing.SPEC
        captured.update(kwargs)
        return outputs

    monkeypatch.setattr(drawing, "build_purchased_fastener_drawing", capture_draw)
    assert drawing.build(adapter) is outputs
    assert captured["item"] == drawing.ITEM
    assert captured["supplier_data"] == drawing.SUPPLIER_DATA
    assert captured["unit"] == "in"

"""Offline part, recipe and seat contracts for dt-vn-pinion-cam-set-screw.

MHA-DT-VN-72 (#4168): the #2-56 x 3/16 flat-point set screw MHA-DT-23's
note 1 supplies loose, one in each cam's tap on the MHA-DT-17 flat.
"""

from __future__ import annotations

import pytest

import _config
import build_dt_vn_pinion_cam_set_screw as part
import dt_pinion_cam_geometry as cam
import dt_pinion_cam_spec as cam_spec
import dt_pinion_lift_rod_spec as rod
import dt_vn_pinion_cam_set_screw_spec as spec
from _appearance import POLISHED_STEEL
from _fastener_catalog import FASTENERS
from _hole_spec import THREAD_MAJOR_MM
from _stock_fastener import RigidTransform
from _test_stock_recipes import discovered_recipes
from diagnostics import diag_build_94355A085 as recipe

STEM = "dt-vn-pinion-cam-set-screw"
IN = 25.4


def test_catalogue_and_recipe_are_the_verified_stock_screw() -> None:
    row = _config.parts(STEM)
    stock = FASTENERS[STEM]
    assert part.SPEC is stock
    assert stock.skus == tuple(row["supplier_skus"]) == (spec.SKU,) == ("94355A085",)
    assert stock.stock_name == row["stock_name"] == "18-8 Stainless Steel Flat-Tip Set Screw"
    assert stock.material == row["material"] == "AISI 304"
    assert row["number"] == "MHA-DT-VN-72"
    assert int(row["quantity"]) == 2  # one per MHA-DT-23 cam
    assert row["process"] == "purchased"
    metadata = discovered_recipes()[spec.SKU]
    assert metadata.module == recipe.__name__
    assert metadata.callable_name == "build_94355A085"
    # #2886: a new purchased SKU models a plain shank at the thread major.
    assert metadata.threaded is False


def test_nominals_are_the_cam_drawings_screw() -> None:
    """The bought screw is the size the cam's tap and its seat checks assume."""
    assert spec.THREAD == cam.SET_SCREW_HOLE_SPEC.size == "#2-56"
    assert spec.MAJOR_DIA == pytest.approx(THREAD_MAJOR_MM["#2-56"], abs=1e-3)
    assert spec.PITCH == pytest.approx(IN / 56.0)
    assert spec.LENGTH == pytest.approx(cam_spec.SET_SCREW_LENGTH_IN * IN)
    assert spec.LENGTH_LIMITS == pytest.approx(
        (cam_spec.SET_SCREW_LENGTH_MIN_MM, cam_spec.SET_SCREW_LENGTH_MAX_MM)
    )
    assert spec.HEX_AF == pytest.approx(0.035 * IN)
    # ASME B18.3 #2 flat point .039-.047.
    assert (spec.POINT_DIA_MIN, spec.POINT_DIA) == pytest.approx((0.039 * IN, 0.047 * IN))


def test_the_flat_point_lands_on_the_rod_flat() -> None:
    """Its largest point fits across the flat's chord, so the point bears on
    the flat, not on the rod's round."""
    flat_half_chord = (
        (rod.ROD_DIA / 2.0) ** 2 - rod.FLAT_HEIGHT**2
    ) ** 0.5
    assert spec.POINT_DIA < 2.0 * flat_half_chord


def test_recipe_body_is_sound() -> None:
    size = recipe.SIZE
    size.check_sound("94355A085")
    assert size.major_dia == spec.MAJOR_DIA
    assert size.length == spec.LENGTH
    assert size.point_dia == spec.POINT_DIA
    assert size.point_chamfer == pytest.approx((spec.MAJOR_DIA - spec.POINT_DIA) / 2.0)
    assert size.volume() > 0.0


def test_the_cam_note_names_the_screw_by_number() -> None:
    assert cam_spec.SET_SCREW_NUMBER == _config.parts(STEM)["number"]
    assert cam_spec.DRAWING_NOTES.startswith(f"1. SUPPLY {cam_spec.SET_SCREW_NUMBER} ")
    assert "ASME" not in cam_spec.DRAWING_NOTES


def test_builder_lifts_the_point_onto_the_top_plane(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}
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
    assert components[0].sku == spec.SKU
    assert components[0].author is recipe.build_94355A085
    assert components[0].transform == RigidTransform(
        translation_mm=(0.0, spec.LENGTH / 2.0, 0.0)
    )
    assert captured["material"] == part.SPEC.material
    assert captured["color"] == POLISHED_STEEL
    # Unthreaded: no simplified-view saver.
    assert "save_threaded_part" not in captured

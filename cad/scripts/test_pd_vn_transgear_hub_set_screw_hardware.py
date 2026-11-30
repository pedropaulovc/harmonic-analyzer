"""Offline part, recipe and joint contracts for pd-vn-transgear-hub-set-screw.

MHA-PD-VN-73 (owner ruling 2026-11-29, #3902) replaces the retired
MHA-PD-VN-69 chord key pin: one #0-80 x 5/32 cup-point set screw, radial in
the MHA-PD-17 hub's base step, cupped onto the MHA-PD-10 feed sleeve's flat.
"""

from __future__ import annotations

import pytest

import _config
import build_pd_vn_transgear_hub_set_screw as part
import pd_transgear_disc_hub_spec as hub
import pd_vn_transgear_hub_set_screw_spec as spec
from _appearance import PANEL_BLACK
from _fastener_catalog import FASTENERS
from _hole_spec import THREAD_MAJOR_MM
from _stock_fastener import RigidTransform
from _test_stock_recipes import discovered_recipes
from diagnostics import diag_build_91375A053 as recipe

STEM = "pd-vn-transgear-hub-set-screw"
IN = 25.4


def test_catalogue_and_recipe_are_the_verified_stock_screw() -> None:
    row = _config.parts(STEM)
    stock = FASTENERS[STEM]
    assert part.SPEC is stock
    assert stock.skus == tuple(row["supplier_skus"]) == (spec.SKU,)
    assert stock.skus == ("91375A053",)
    assert (
        stock.stock_name
        == row["stock_name"]
        == "Alloy Steel Cup-Tip Set Screw"
    )
    assert stock.material == row["material"] == "Alloy Steel"
    assert row["number"] == "MHA-PD-VN-73"
    assert int(row["quantity"]) == 2  # the hub's and the MHA-PD-29 nut's lock
    assert row["finish"] == "black oxide"
    assert row["process"] == "purchased"
    metadata = discovered_recipes()[spec.SKU]
    assert metadata.module == recipe.__name__
    assert metadata.callable_name == "build_91375A053"
    # #2886: a new purchased SKU models a plain shank at the thread major.
    assert metadata.threaded is False


def test_nominals_are_the_catalogue_size() -> None:
    assert spec.THREAD == "#0-80"
    assert spec.MAJOR_DIA == pytest.approx(THREAD_MAJOR_MM["#0-80"], abs=1e-3)
    assert spec.LENGTH == pytest.approx(5.0 / 32.0 * IN)
    assert spec.PITCH == pytest.approx(IN / 80.0)
    assert spec.HEX_AF == pytest.approx(0.028 * IN)
    # ASME B18.3: #0 cup point .033 max; +/-.01 on lengths to 5/8.
    assert spec.CUP_DIA == pytest.approx(0.033 * IN)
    assert spec.LENGTH_LIMITS == pytest.approx(
        ((5.0 / 32.0 - 0.01) * IN, (5.0 / 32.0 + 0.01) * IN)
    )
    assert spec.POINT_LENGTH == pytest.approx(spec.PITCH)
    assert spec.SOCKET_CHAMFER == pytest.approx(0.75 * spec.PITCH)


def test_recipe_body_is_sound() -> None:
    size = recipe.SIZE
    size.check_sound("91375A053")
    assert size.major_dia == spec.MAJOR_DIA
    assert size.length == spec.LENGTH
    assert size.cup_dia == spec.CUP_DIA
    assert size.web_between_apexes() > 0.0
    assert size.revolved_volume() > size.socket_volume() + size.drill_point_volume()


def test_the_hub_joint_reads_this_spec() -> None:
    """The joint's checks live in the hub spec, which imports this one."""
    assert hub.SET_SCREW is spec
    assert hub.SET_SCREW_NUMBER == "MHA-PD-VN-73"
    assert hub.SET_SCREW_ENGAGEMENT_D >= hub.SET_SCREW_ENGAGEMENT_FLOOR_D == 1.5
    assert hub.SET_SCREW_FLAT_END_CLEARANCE_WORST > 0.0
    assert hub.SET_SCREW_NOSE_CLEARANCE_WORST > 0.0
    assert hub.SET_SCREW_FLAT_CHORD_MIN > spec.CUP_DIA
    assert hub.SET_SCREW_TORQUE_MARGIN >= hub.SET_SCREW_TORQUE_MARGIN_MIN


def test_builder_lifts_the_cup_onto_the_top_plane(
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
    assert components[0].author is recipe.build_91375A053
    assert components[0].transform == RigidTransform(
        translation_mm=(0.0, spec.LENGTH / 2.0, 0.0)
    )
    assert captured["material"] == part.SPEC.material
    assert captured["color"] == PANEL_BLACK
    # Unthreaded: no simplified-view saver.
    assert "save_threaded_part" not in captured

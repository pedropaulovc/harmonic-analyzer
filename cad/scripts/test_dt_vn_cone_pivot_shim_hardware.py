"""Offline part, recipe and stack contracts for dt-vn-cone-pivot-shim (MHA-DT-VN-73).

Owner ruling 2026-12-08 (Pedro, "(c) relief only when needed", M3): no top
relief on a MHA-DT-20 bar at or under the MHA-DT-VN-52 shoulder; these shims,
stacked under the head at MHA-DT-00, take up that shake.
"""

from __future__ import annotations

import pytest

import _config
import build_dt_vn_cone_pivot_shim as part
import dt_cone_swing_platform_spec as platform
import dt_vn_cone_pivot_screw_spec as screw
import dt_vn_cone_pivot_shim_spec as spec
from _fastener_catalog import FASTENERS
from _test_stock_recipes import discovered_recipes
from diagnostics import diag_build_25100 as recipe

STEM = "dt-vn-cone-pivot-shim"
IN = 25.4


def test_catalogue_row_is_the_registered_purchased_part() -> None:
    row = _config.parts(STEM)
    stock = FASTENERS[STEM]
    assert part.SPEC is stock
    assert stock.skus == tuple(row["supplier_skus"]) == (spec.SKU,)
    assert stock.supplier == row["supplier"] == "Precision Brand"
    assert stock.material == row["material"] == part.MATERIAL
    assert row["process"] == "purchased"
    assert int(row["quantity"]) == spec.COUNT == 1
    metadata = discovered_recipes()[spec.SKU]
    assert metadata.module == recipe.__name__
    assert metadata.threaded is False


def test_shim_fits_the_screw_it_stacks_under() -> None:
    # 1/4 ID on the VN-52 shoulder, 3/8 OD matching its head.
    assert spec.ID == pytest.approx(screw.SHOULDER_DIA)
    assert spec.OD == pytest.approx(screw.HEAD_DIA)


def test_stack_covers_every_unrelieved_bar_and_the_set_reaches_it() -> None:
    # The shake a bar at or under the shoulder leaves: from zero (bar equal
    # to the shoulder) to the longest shoulder over the thinnest bar.
    shoulder_max = screw.SHOULDER_LEN + max(screw.SHOULDER_LEN_BAND)
    bar_min = platform.PLATE_THICKNESS - platform.PLATE_STOCK_BAND
    assert (shoulder_max - bar_min) / IN == pytest.approx(spec.STACK_MAX_IN)
    # Every .001 step to that stack is one shim of the set or a pair of them.
    thou = {round(t * 1000, 1) for t in spec.SET_THICKNESSES_IN}
    for step in range(1, round(spec.STACK_MAX_IN * 1000) + 1):
        assert step in thou or any(step - a in thou for a in thou), step
    # The modelled part is the set's thinnest.
    assert spec.MODEL_THICKNESS_IN == min(spec.SET_THICKNESSES_IN) == 0.001

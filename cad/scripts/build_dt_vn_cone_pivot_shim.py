r"""Purchased MHA-DT-VN-73 cone pivot shim: Precision Brand 25100, the .001.

One 1/4 ID x 3/8 OD steel arbor shim from the 25100 set, the set's thinnest
(``dt_vn_cone_pivot_shim_spec``); stacked as required under the MHA-DT-VN-52
head at MHA-DT-00, which lists it AS REQ'D and does not place it.  The stock
recipe ``diagnostics/diag_build_25100.py`` models the annulus with one face
on y = 0 and the head side at y = MODEL_THICKNESS.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_vn_cone_pivot_shim.py
"""

from __future__ import annotations

import sys

from _appearance import POLISHED_STEEL
from _fastener_catalog import fastener
from _session import run_build
from _stock_fastener import StockComponent, build_stock_fastener
from diagnostics.diag_build_25100 import build_25100
from dt_vn_cone_pivot_shim_spec import SKU

PART_NAME = "dt-vn-cone-pivot-shim"
SPEC = fastener(PART_NAME)
MATERIAL = SPEC.material


def build(adapter) -> dict[str, str]:
    return build_stock_fastener(
        adapter,
        part_name=PART_NAME,
        components=(StockComponent(sku=SKU, author=build_25100),),
        material=MATERIAL,
        color=POLISHED_STEEL,
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

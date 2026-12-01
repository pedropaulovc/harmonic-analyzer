r"""Purchased MHA-PD-VN-73 transgear hub set screw: McMaster 91375A053, black.

A #0-80 x 5/32 hex socket cup-point set screw, radial in the MHA-PD-17 hub's
base step on its -Y side, cupped onto the MHA-PD-10 feed sleeve's D-flat
(``pd_vn_transgear_hub_set_screw_spec``; owner ruling 2026-11-29, #3902).
The stock recipe ``diagnostics/diag_build_91375A053.py`` models the socket,
drill point and cup on a plain shank at the thread major (#2886), so the
part saves without simplified views.  The body is lifted so the cup end sits
on the Top plane at y = 0 and the socket face at y = LENGTH; the assembly
stands it cup-down on the flat.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_vn_transgear_hub_set_screw.py
"""

from __future__ import annotations

import sys

from _appearance import PANEL_BLACK
from _session import run_build
from _fastener_catalog import fastener
from _stock_fastener import RigidTransform, StockComponent, build_stock_fastener
from diagnostics.diag_build_91375A053 import HALF, build_91375A053
from pd_vn_transgear_hub_set_screw_spec import SKU

PART_NAME = "pd-vn-transgear-hub-set-screw"
SPEC = fastener(PART_NAME)
MATERIAL = SPEC.material  # alloy steel, black oxide


def build(adapter) -> dict[str, str]:
    return build_stock_fastener(
        adapter,
        part_name=PART_NAME,
        components=(
            StockComponent(
                sku=SKU,
                author=build_91375A053,
                transform=RigidTransform(translation_mm=(0.0, HALF, 0.0)),
            ),
        ),
        material=MATERIAL,
        color=PANEL_BLACK,
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

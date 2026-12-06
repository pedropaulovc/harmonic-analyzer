r"""Purchased MHA-DT-VN-72 pinion cam set screw: McMaster 94355A085, 18-8.

A #2-56 x 3/16 hex socket flat-point set screw in each MHA-DT-23 cam's tap,
its point on the MHA-DT-17 lift rod's flat (``dt_vn_pinion_cam_set_screw_spec``).
The stock recipe ``diagnostics/diag_build_94355A085.py`` models the socket,
drill point and flat point on a plain shank at the thread major (#2886), so
the part saves without simplified views.  The body is lifted so the point
sits on the Top plane at y = 0 and the socket face at y = LENGTH; the
assembly stands it point-first on the flat.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_vn_pinion_cam_set_screw.py
"""

from __future__ import annotations

import sys

from _appearance import POLISHED_STEEL
from _session import run_build
from _fastener_catalog import fastener
from _stock_fastener import RigidTransform, StockComponent, build_stock_fastener
from diagnostics.diag_build_94355A085 import HALF, build_94355A085
from dt_vn_pinion_cam_set_screw_spec import SKU

PART_NAME = "dt-vn-pinion-cam-set-screw"
SPEC = fastener(PART_NAME)
MATERIAL = SPEC.material  # 18-8 stainless


def build(adapter) -> dict[str, str]:
    return build_stock_fastener(
        adapter,
        part_name=PART_NAME,
        components=(
            StockComponent(
                sku=SKU,
                author=build_94355A085,
                transform=RigidTransform(translation_mm=(0.0, HALF, 0.0)),
            ),
        ),
        material=MATERIAL,
        color=POLISHED_STEEL,
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

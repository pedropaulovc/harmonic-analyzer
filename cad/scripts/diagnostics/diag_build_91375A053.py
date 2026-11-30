r"""McMaster 91375A053 -- #0-80 x 5/32 alloy steel cup-tip set screw.

Catalogue dimensions were read live on 2026-11-29 from the product page
(``_mcmaster_91375a053``).  A new purchased SKU (#2886): the 91375A
family's socket, drill point and cup on a plain shank at the #0-80 basic
major; the thread is not modelled.  The cup, socket depth and chamfers are
family assumptions (``diag_mcmaster_set_screw_plain``), not verified vendor
geometry.  No vendor model has been harvested.

Run standalone (SolidWorks open); without a vendor file this is catalog-only::

    uv run python cad\scripts\diagnostics\diag_build_91375A053.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _telemetry  # noqa: E402
from _check import check  # noqa: E402
from _session import run_build  # noqa: E402
from _stock_recipe import stock_recipe  # noqa: E402
from _mcmaster_91375a053 import CUP_DIA, HEX_AF, LENGTH, MAJOR_DIA, PITCH  # noqa: E402
from diagnostics.diag_mcmaster_lib import (  # noqa: E402
    OUT_DIR,
    assert_seat_sketch_baseline,
    close_all,
    export_views,
    mass_properties,
)
from diagnostics.diag_mcmaster_set_screw_plain import (  # noqa: E402
    CupSetScrew,
    build_plain_cup_set_screw,
)

SIZE = CupSetScrew(
    major_dia=MAJOR_DIA, length=LENGTH, pitch=PITCH, hex_af=HEX_AF, cup_dia=CUP_DIA
)
HALF = SIZE.half


@stock_recipe("91375A053", threaded=False)
def build_91375A053(adapter, truth=None):
    build_plain_cup_set_screw(adapter, SIZE, "91375A053")


def build_catalog(adapter) -> dict[str, str]:
    """Build and save the catalog recipe without claiming vendor equivalence."""
    with _telemetry.span("catalog.build", label="91375A053"):
        check("create_part 91375A053", adapter.create_part())
        assert_seat_sketch_baseline(adapter, "91375A053")
        build_91375A053(adapter)
        props = mass_properties(adapter)
        if not props["volume_mm3"] > 0.0:
            raise RuntimeError("91375A053 catalog build has no solid volume")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / "91375A053-catalog.SLDPRT"
        check(f"save -> {path}", adapter.save_file(str(path.resolve())))
        artefacts = {"sldprt": str(path)}
        artefacts.update(export_views(adapter, "91375A053-catalog"))
        _telemetry.success(
            f"91375A053 catalog build saved: volume {props['volume_mm3']:.4f} mm^3"
        )
        close_all(adapter)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build_catalog))

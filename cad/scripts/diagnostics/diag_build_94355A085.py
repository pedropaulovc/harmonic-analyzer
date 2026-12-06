r"""McMaster 94355A085 -- #2-56 x 3/16 18-8 stainless flat-tip set screw.

Catalogue dimensions were read live on 2026-12-06 from the product page
(``_mcmaster_94355a085``).  A new purchased SKU (#2886): the socket, drill
point and ASME B18.3 flat point on a plain shank at the #2-56 basic major;
the thread is not modelled.  The chamfers, socket depth and drill point are
family assumptions (``diag_mcmaster_flat_set_screw_plain``), not verified
vendor geometry.  No vendor model has been harvested.

Run standalone (SolidWorks open); without a vendor file this is catalog-only::

    uv run python cad\scripts\diagnostics\diag_build_94355A085.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _telemetry  # noqa: E402
from _check import check  # noqa: E402
from _session import run_build  # noqa: E402
from _stock_recipe import stock_recipe  # noqa: E402
from _mcmaster_94355a085 import HEX_AF, LENGTH, MAJOR_DIA, PITCH, POINT_DIA  # noqa: E402
from diagnostics.diag_mcmaster_lib import (  # noqa: E402
    OUT_DIR,
    assert_seat_sketch_baseline,
    close_all,
    export_views,
    mass_properties,
)
from diagnostics.diag_mcmaster_flat_set_screw_plain import (  # noqa: E402
    FlatSetScrew,
    build_plain_flat_set_screw,
)

SIZE = FlatSetScrew(
    major_dia=MAJOR_DIA, length=LENGTH, pitch=PITCH, hex_af=HEX_AF, point_dia=POINT_DIA
)
HALF = SIZE.half


@stock_recipe("94355A085", threaded=False)
def build_94355A085(adapter, truth=None):
    build_plain_flat_set_screw(adapter, SIZE, "94355A085")


def build_catalog(adapter) -> dict[str, str]:
    """Build and save the catalog recipe without claiming vendor equivalence."""
    with _telemetry.span("catalog.build", label="94355A085"):
        check("create_part 94355A085", adapter.create_part())
        assert_seat_sketch_baseline(adapter, "94355A085")
        build_94355A085(adapter)
        props = mass_properties(adapter)
        if not props["volume_mm3"] > 0.0:
            raise RuntimeError("94355A085 catalog build has no solid volume")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / "94355A085-catalog.SLDPRT"
        check(f"save -> {path}", adapter.save_file(str(path.resolve())))
        artefacts = {"sldprt": str(path)}
        artefacts.update(export_views(adapter, "94355A085-catalog"))
        _telemetry.success(
            f"94355A085 catalog build saved: volume {props['volume_mm3']:.4f} mm^3"
        )
        close_all(adapter)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build_catalog))

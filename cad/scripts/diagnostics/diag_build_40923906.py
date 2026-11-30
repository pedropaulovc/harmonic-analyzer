r"""MSC 40923906 -- 1/4-20 x 4 in zinc-plated steel slotted fillister screw.

Value Collection, MSC Industrial Supply: SAE J82 steel, zinc, ASME B18.6.3.
The selected catalog identity and 4 in under-head length come from MSC's
primary search result for https://www.mscdirect.com/product/details/40923906.
The product page read live on 2026-11-30 gives Mfr# 1464MSL and no thread
length; MSC's product photograph shows the thread running up to the head,
and 1464MSL is listed "Fully Threaded" (``_msc_40923906``).  No stock price
or live inventory is asserted.

This is a catalog-only ideal native model, not vendor CAD or a measured
replica.  The head retains the existing ASME B18.6.3 1/4 maxima (height
0.237 in, diameter 0.414 in).  The supplied under-head length is 101.6 mm;
MHA-DT-VN-61's builder alone cuts it to fit.  The full-shank helical thread
matches the supplied screw (threaded full length); the 90280A* family laws for
the head shape, slot, tip and runout are retained as modeling conventions, not
verified dimensions of the supplied screw.

There is no vendor-model replica gate: the standalone run is catalog-only
-- it builds the recipe, checks its mass properties are sane and saves it
under cad/out/reference for inspection.

Run standalone (SolidWorks open)::

    uv run python cad\scripts\diagnostics\diag_build_40923906.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _stock_recipe import stock_recipe  # noqa: E402

from _msc_40923906 import FILLISTER_SIZE  # noqa: E402
from diagnostics.diag_mcmaster_fillister import build_fillister  # noqa: E402

PART_NO = "40923906"


@stock_recipe("40923906", threaded=True)
def build_40923906(adapter, truth=None):
    build_fillister(adapter, PART_NO, FILLISTER_SIZE)


def build_catalog(adapter) -> dict[str, str]:
    """Catalog-only run: build the recipe and save it, no vendor truth."""
    import _telemetry
    if __package__:
        from . import _script_paths  # noqa: F401
    else:
        import _script_paths  # noqa: F401
    from _check import check
    from diagnostics.diag_mcmaster_lib import (
        OUT_DIR,
        assert_seat_sketch_baseline,
        close_all,
        export_views,
        mass_properties,
    )

    with _telemetry.span("catalog.build", label=PART_NO):
        check(f"create_part {PART_NO}", adapter.create_part())
        assert_seat_sketch_baseline(adapter, PART_NO)
        build_40923906(adapter)
        props = mass_properties(adapter)
        if not props["volume_mm3"] > 0.0:
            raise RuntimeError(f"{PART_NO} catalog build has no solid volume")
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / f"{PART_NO}-catalog.SLDPRT"
        check(f"save -> {path}", adapter.save_file(str(path.resolve())))
        artefacts = {"sldprt": str(path)}
        artefacts.update(export_views(adapter, f"{PART_NO}-catalog"))
        _telemetry.success(
            f"{PART_NO} catalog build saved: volume {props['volume_mm3']:.4f} mm^3"
        )
        close_all(adapter)
    return artefacts


if __name__ == "__main__":
    from _session import run_build

    sys.exit(run_build(build_catalog))

r"""Precision Brand 25100 -- steel arbor shim, 1/4 ID x 3/8 OD, the set's .001.

Used as dt-vn-cone-pivot-shim (MHA-DT-VN-73).  The catalogue facts and the
part frame are ``dt_vn_cone_pivot_shim_spec``'s.  The model is one Top-plane
ID x OD annulus extruded blind MODEL_THICKNESS along +Y from the y = 0 face.

No vendor model exists, so it has no replica gate: the standalone run is
catalog-only, building the recipe, checking the solid and saving it under
cad/out/reference.

Run standalone (SolidWorks open)::

    uv run python cad\scripts\diagnostics\diag_build_25100.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _stock_recipe import stock_recipe  # noqa: E402

if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check  # noqa: E402
from _feature_tree import name_last_feature  # noqa: E402
from _part_checks import volume_check  # noqa: E402
from _sketch_circle import define_circle  # noqa: E402
from diagnostics.diag_mcmaster_lib import no_sketch_inference  # noqa: E402
from dt_vn_cone_pivot_shim_spec import (  # noqa: E402
    ID,
    MODEL_THICKNESS,
    OD,
    SKU,
    shim_volume,
)

PART_NO = SKU


@stock_recipe("25100", threaded=False)
def build_25100(adapter, truth=None):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_sketch shim annulus", adapter.create_sketch("Top"))
    with no_sketch_inference(adapter):
        define_circle(adapter, 0.0, 0.0, OD / 2.0, "shim OD")
        define_circle(adapter, 0.0, 0.0, ID / 2.0, "shim ID")
    check("exit_sketch shim annulus", adapter.exit_sketch())
    name_last_feature(adapter, "ShimProfile")
    check(
        "extrude shim",
        adapter.create_extrusion(ExtrusionParameters(depth=MODEL_THICKNESS)),
    )
    name_last_feature(adapter, "ShimBody")
    volume = shim_volume()
    volume_check(adapter, "shim", volume, 0.005 * volume)


def build_catalog(adapter) -> dict[str, str]:
    """Catalog-only run: build the recipe and save it, no vendor truth."""
    import _telemetry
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
        build_25100(adapter)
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
    from _session import run_build  # noqa: E402 -- diagnostic path bootstrap

    sys.exit(run_build(build_catalog))

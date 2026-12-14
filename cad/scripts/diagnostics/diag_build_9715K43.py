r"""McMaster 9715K43 -- high-carbon steel curved disc spring for a 0.190" shaft.

Used as transgear-pivot-spring (MHA-PD-VN-63).  The catalogue facts and the part
frame are ``pd_vn_transgear_pivot_spring_spec``'s.  The solid is a true
single-axis cylindrically curved disc spring: a concentric-arc strip sketched on
the Right plane (bowing along recipe Z, height along recipe +Y from the two
outer-rim contact points at y = 0 up to the crest at y = MODEL_HEIGHT),
extruded mid-plane along X, then trimmed on the Top plane outside OD and bored
through at ID.  The production build turns the body by Rx(+90 deg) so recipe +Y
becomes part +Z and the cylindrical bow runs along part Y (passing squarely
through the paper-drive assembly's Section A-A).

The arch sketch's driving parameters (``ArchInnerRadius``, ``ArchOuterRadius``,
``ArchCenterOffset``) let the production build derive the as-supplied free-state
configuration at ``FREE_HEIGHT`` without duplicating features.

A 3-D model is offered on the page but none was fetched or harvested, so it
has no replica gate: the standalone run is catalog-only, building the recipe,
checking the solid and saving it under cad/out/reference.

Run standalone (SolidWorks open)::

    uv run python cad\scripts\diagnostics\diag_build_9715K43.py
"""

from __future__ import annotations

import math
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
from _sketch import (  # noqa: E402
    SketchDims,
    add_line_chain,
    dimension_between,
    ensure_fully_defined,
)
from _sketch_chains import define_rectilinear_chain  # noqa: E402
from _sketch_circle import define_circle  # noqa: E402
from diagnostics.diag_mcmaster_lib import no_sketch_inference  # noqa: E402
from pd_vn_transgear_pivot_spring_spec import (  # noqa: E402
    ARCH_BLANK_MARGIN,
    ID,
    MODEL_HEIGHT,
    OD,
    OUTER_TRIM_MARGIN,
    SKU,
    arch_geometry,
    spring_volume,
)

PART_NO = SKU
ARCH_PROFILE_FEATURE = "SpringArchProfile"
ARCH_DIMENSION_NAMES = ("ArchInnerRadius", "ArchOuterRadius", "ArchCenterOffset")


def arch_profile_points(
    height_mm: float = MODEL_HEIGHT,
) -> tuple[float, float, float, float, float, float]:
    """Arch sketch geometry on the Right plane: (R_i, R_o, center_y, x_ext, y_i, y_o)."""
    r_inner, r_outer, center_y = arch_geometry(height_mm)
    x_ext = OD / 2.0 + ARCH_BLANK_MARGIN
    y_inner = center_y + math.sqrt(r_inner**2 - x_ext**2)
    y_outer = center_y + math.sqrt(r_outer**2 - x_ext**2)
    return r_inner, r_outer, center_y, x_ext, y_inner, y_outer


@stock_recipe("9715K43", threaded=False)
def build_9715K43(adapter, truth=None):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    r_inner, r_outer, center_y, x_ext, y_inner, y_outer = arch_profile_points(
        MODEL_HEIGHT
    )
    blank_depth = OD + 2.0 * ARCH_BLANK_MARGIN
    outer_half = OD / 2.0 + OUTER_TRIM_MARGIN

    # 1. Cylindrical arch blank on Right plane (bowing along recipe Z, height +Y).
    check("create_sketch spring arch", adapter.create_sketch("Right"))
    dims = SketchDims()
    with no_sketch_inference(adapter):
        # CCW arcs from right (+x_ext) over the top crest (0, y) to left (-x_ext).
        inner_arc = check(
            "add inner arch arc",
            adapter.add_arc(0.0, center_y, x_ext, y_inner, -x_ext, y_inner),
        )
        outer_arc = check(
            "add outer arch arc",
            adapter.add_arc(0.0, center_y, x_ext, y_outer, -x_ext, y_outer),
        )
        right_cap = check(
            "add right arch cap",
            adapter.add_line(x_ext, y_inner, x_ext, y_outer),
        )
        left_cap = check(
            "add left arch cap",
            adapter.add_line(-x_ext, y_inner, -x_ext, y_outer),
        )
        check(
            "concentric arch arcs",
            adapter.add_sketch_constraint(outer_arc, inner_arc, "concentric"),
        )
        check(
            "center arch on Y axis",
            adapter.add_sketch_constraint(
                f"{inner_arc}.center", "origin", "vertical_points"
            ),
        )
        check(
            "vertical right cap",
            adapter.add_sketch_constraint(right_cap, None, "vertical"),
        )
        check(
            "vertical left cap",
            adapter.add_sketch_constraint(left_cap, None, "vertical"),
        )
        for line_pt, arc_pt, label in (
            (f"{right_cap}.start", f"{inner_arc}.start", "right inner corner"),
            (f"{right_cap}.end", f"{outer_arc}.start", "right outer corner"),
            (f"{left_cap}.start", f"{inner_arc}.end", "left inner corner"),
            (f"{left_cap}.end", f"{outer_arc}.end", "left outer corner"),
        ):
            check(
                f"close {label}",
                adapter.add_sketch_constraint(line_pt, arc_pt, "coincident"),
            )
        dimension_between(
            adapter,
            f"{right_cap}.start",
            "origin",
            "horizontal_distance",
            x_ext,
            "arch right half-width",
        )
        dims.record("ArchHalfWidthRight")
        dimension_between(
            adapter,
            f"{left_cap}.start",
            "origin",
            "horizontal_distance",
            x_ext,
            "arch left half-width",
        )
        dims.record("ArchHalfWidthLeft")
        check(
            "dimension inner arch radius",
            adapter.add_sketch_dimension(inner_arc, None, "radial", r_inner),
        )
        dims.record("ArchInnerRadius")
        check(
            "dimension outer arch radius",
            adapter.add_sketch_dimension(outer_arc, None, "radial", r_outer),
        )
        dims.record("ArchOuterRadius")
        dimension_between(
            adapter,
            f"{inner_arc}.center",
            "origin",
            "vertical_distance",
            abs(center_y),
            "arch center offset below bearing plane",
        )
        dims.record("ArchCenterOffset")
    ensure_fully_defined(adapter, ARCH_PROFILE_FEATURE)
    check("exit_sketch spring arch", adapter.exit_sketch())
    name_last_feature(adapter, ARCH_PROFILE_FEATURE)
    dims.apply(adapter, ARCH_PROFILE_FEATURE)
    check(
        "extrude curved spring blank",
        adapter.create_extrusion(
            ExtrusionParameters(depth=blank_depth, both_directions=True)
        ),
    )
    name_last_feature(adapter, "SpringArchBlank")

    # 2. Trim outside OD on Top plane (outer square minus OD circle).
    check("create_sketch outer trim", adapter.create_sketch("Top"))
    trim_dims = SketchDims()
    square = [
        (-outer_half, -outer_half),
        (-outer_half, outer_half),
        (outer_half, outer_half),
        (outer_half, -outer_half),
    ]
    with no_sketch_inference(adapter):
        lines = add_line_chain(adapter, square, close=True)
        define_rectilinear_chain(
            adapter, lines, square, label="outer trim boundary", dims=trim_dims
        )
        define_circle(
            adapter, 0.0, 0.0, OD / 2.0, "spring OD trim", dims=trim_dims,
            names=(None, None, "SpringOD"),
        )
    ensure_fully_defined(adapter, "SpringOuterTrimProfile")
    check("exit_sketch outer trim", adapter.exit_sketch())
    name_last_feature(adapter, "SpringOuterTrimProfile")
    trim_dims.apply(adapter, "SpringOuterTrimProfile")
    check(
        "cut outside spring OD",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=10.0, both_directions=True)
        ),
    )
    name_last_feature(adapter, "SpringOuterTrim")

    # 3. Cut center bore ID on Top plane.
    check("create_sketch spring bore", adapter.create_sketch("Top"))
    bore_dims = SketchDims()
    with no_sketch_inference(adapter):
        define_circle(
            adapter, 0.0, 0.0, ID / 2.0, "spring ID bore", dims=bore_dims,
            names=(None, None, "SpringID"),
        )
    ensure_fully_defined(adapter, "SpringBoreProfile")
    check("exit_sketch spring bore", adapter.exit_sketch())
    name_last_feature(adapter, "SpringBoreProfile")
    bore_dims.apply(adapter, "SpringBoreProfile")
    check(
        "cut spring ID bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=10.0, both_directions=True)
        ),
    )
    name_last_feature(adapter, "SpringBody")

    volume = spring_volume(MODEL_HEIGHT)
    volume_check(adapter, "curved disc spring", volume, 0.005 * volume)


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
        build_9715K43(adapter)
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

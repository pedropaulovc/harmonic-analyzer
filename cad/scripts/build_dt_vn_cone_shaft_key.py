r"""Build MHA-DT-VN-71 from complete 98830A511 key stock, then cut it to length.

Owner decision C1 keyed, 2026-11-09 (PR #1992): the 1/16 square key in
MHA-DT-04's land-1 keyseat (``dt_vn_cone_shaft_key_spec``).  The stock
recipe ``diagnostics/diag_build_98830A511.py`` models the whole 12 in bar;
the native ``CutLength`` (``KeyCutProfile``, marked for the drawing at the
title block's .XX) drives the cut plane from the south end, and the cut
removes the rest of the bar.  The section stays the stock's, its two sizes
(``KeyProfile``) marked for the drawing as the supplier's reference.  The
two bottom long edges then take one 45-degree chamfer feature
(``KeyBottomChamfer``, owner ruling 2026-11-29, keyseat option A), at its
nominal leg; the sheet prints it as a leader note.

Frame (the spec's): origin at the south end on the bottom face, mid-width;
length along +Z, height along +X (bottom face on the Right Plane), width
centred on the Top Plane.  The cut is sketched on the Right Plane, whose
sketch x is model -Z (the MHA-DT-VN-59 pin builder's convention).

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_vn_cone_shaft_key.py
"""

from __future__ import annotations

import sys
from functools import wraps

from _appearance import POLISHED_STEEL
from _check import check
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_precision import apply_drawing_precision
from _fastener_catalog import fastener
from _feature_tree import name_last_feature
from _part_checks import volume_check
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
)
from _stock_fastener import StockComponent, build_stock_fastener
from diagnostics.diag_build_98830A511 import build_98830A511
from diagnostics.diag_mcmaster_lib import no_sketch_inference
from dt_vn_cone_shaft_key_spec import (
    BOTTOM_CHAMFER,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    LENGTH,
    SIZE,
    SKU,
    STOCK_LENGTH,
)

PART_NAME = "dt-vn-cone-shaft-key"
SPEC = fastener(PART_NAME)
MATERIAL = SPEC.material


# The cutter stands one key size clear of the bar on every side but its cut
# face.  Sketch y (model Y) spans the width's +/-SIZE/2 plus that clearance;
# the cut is mid-plane about the Right Plane, the bottom face (model x = 0),
# so its half depth reaches the clearance past the top face (x = SIZE) and
# further still below the bottom (Codjiflo #2331 P3: at a 2 * SIZE depth its
# far face lay on the top face).
CUTTER_CLEARANCE = SIZE
CUTTER_HALF_HEIGHT = SIZE / 2.0 + CUTTER_CLEARANCE
CUT_DEPTH = 2.0 * (SIZE + CUTTER_CLEARANCE)


def _cut_stock(adapter) -> None:
    """Cut the bar at ``CutLength`` from its south end; the cutter's other
    edges and faces stand ``CUTTER_CLEARANCE`` (one key size) clear of the
    bar."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    margin = CUTTER_HALF_HEIGHT
    far = STOCK_LENGTH + CUTTER_CLEARANCE
    dims = SketchDims()
    check("create_sketch key cut", adapter.create_sketch("Right"))
    with no_sketch_inference(adapter):
        # Right sketch x is model -Z: the kept key lies at x in [-LENGTH, 0].
        lines = add_line_chain(
            adapter,
            [(-LENGTH, -margin), (-far, -margin), (-far, margin), (-LENGTH, margin)],
        )
        for line, relation in zip(
            lines, ("horizontal", "vertical", "horizontal", "vertical"), strict=True
        ):
            check(
                f"key cut {relation} {line}",
                adapter.add_sketch_constraint(line, None, relation),
            )
        # The general anchor dimensions x first (the cut length), then y.
        anchor_point_to_origin(
            adapter, f"{lines[0]}.start", -LENGTH, -margin, "key cut plane"
        )
        dims.record("CutLength")
        dims.record("CutterBottom")
        dimension_between(
            adapter,
            f"{lines[0]}.start",
            f"{lines[0]}.end",
            "horizontal_distance",
            far - LENGTH,
            "key cutter reach",
        )
        dims.record("CutterReach")
        dimension_between(
            adapter,
            f"{lines[1]}.start",
            f"{lines[1]}.end",
            "vertical_distance",
            2.0 * margin,
            "key cutter height",
        )
        dims.record("CutterHeight")
        ensure_fully_defined(adapter, "key cut")
    check("exit_sketch key cut", adapter.exit_sketch())
    name_last_feature(adapter, "KeyCutProfile")
    dims.apply(adapter, "KeyCutProfile")
    check(
        "cut key to length",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=CUT_DEPTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "KeyCut")
    volume = SIZE * SIZE * LENGTH
    volume_check(adapter, "key cut to length", volume, 0.005 * volume)


# The two bottom long edges, picked mid-length on the bottom face's two long
# sides (model x = 0, y = +/-SIZE/2).  Each chamfer removes a right triangle
# of legs BOTTOM_CHAMFER along the whole length.
BOTTOM_EDGE_POINTS = tuple((0.0, side * SIZE / 2.0, LENGTH / 2.0) for side in (-1.0, 1.0))
BOTTOM_CHAMFER_VOLUME = BOTTOM_CHAMFER**2 * LENGTH


def _chamfer_bottom_edges(adapter) -> None:
    """File-break the two bottom long edges: one native 45-degree chamfer."""
    check(
        "chamfer the key's two bottom long edges",
        adapter.add_chamfer(BOTTOM_CHAMFER, [list(point) for point in BOTTOM_EDGE_POINTS]),
    )
    name_last_feature(adapter, "KeyBottomChamfer")
    volume = SIZE * SIZE * LENGTH - BOTTOM_CHAMFER_VOLUME
    volume_check(adapter, "key with its bottom edges chamfered", volume, 0.005 * volume)


def _manufacturing_controls(adapter) -> None:
    clear_dimensions_for_drawing(adapter)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    for feature, names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature, names)
    apply_drawing_properties(adapter, PART_NAME, {"Manufacturing Notes": DRAWING_NOTES})


@wraps(build_98830A511)
def _cut_to_length(adapter, truth=None):
    # The shared recipe builds the supplied bar; the cut makes the key.
    build_98830A511(adapter, truth)
    _cut_stock(adapter)
    _chamfer_bottom_edges(adapter)
    _manufacturing_controls(adapter)
    force_rebuild(adapter)


def build(adapter) -> dict[str, str]:
    return build_stock_fastener(
        adapter,
        part_name=PART_NAME,
        components=(StockComponent(sku=SKU, author=_cut_to_length),),
        material=MATERIAL,
        color=POLISHED_STEEL,
    )


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Create the manufacturing drawing for MHA-DT-03-TL-06, the keyed arbor's key.

Shop tooling (issue #2465): 1/16 square undersized key stock cut to length
(``dt_cone_gear_tl_arbor_key_spec``). Its section prints as the stock's
fraction reference on the end view with its two bottom chamfers (owner
ruling 2026-11-29, keyseat option A), its cut length at the title block's
.XX on the side view (MHA-DT-VN-71's sheet); the kit (MHA-DT-03-TL-05)
bonds it.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from solidworks_mcp.adapters.solidworks.drawing import dimension_name, place_view

from _check import check
from _com import _early_bound
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    stamp_drawing_summary,
)
from _drawing_dimension_import import curate_view_dimensions
from _drawing_dimensions import assert_imported_precision, set_dimension_callouts
from _drawing_notes import add_property_linked_note
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_view_display import set_hidden_lines_removed
from _feature_requirements import part_metadata, requirement
from _gtol_planar import PlanarFace
from _machinist_review_mode import MachinistReviewMode
from _part_properties import part_drawing_unit
from _paths import CAD_ROOT
from _printed_limits import limits
from _session import run_build
from _supplier_dimensions import supplier_reference_dimension
import _telemetry
from dt_cone_gear_tl_arbor_key_spec import (
    BOTTOM_CHAMFER,
    BOTTOM_CHAMFER_CLEARS,
    BOTTOM_CHAMFER_COUNT,
    BOTTOM_CHAMFER_SUFFIX,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION_BY_NAME,
    LENGTH,
    SIZE,
    SIZE_BAND,
    STOCK_FRACTION_DENOMINATOR,
    STOCK_FRACTION_DIMENSIONS,
)


MACHINIST_REVIEW = MachinistReviewMode.ENFORCE

SPEC = DRAWINGS_BY_NAME["dt_cone_gear_tl_arbor_key"]
PART_STEM = SPEC.artifact_stem
SOURCE = CAD_ROOT / "out" / "sldprt" / f"{PART_STEM}.SLDPRT"
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
SLDDRW = OUTPUTS.slddrw
PDF = OUTPUTS.pdf
PNG = OUTPUTS.png

# Every view at the sheet's 8:1: the .0625 section spans 12.7 mm and the .14
# length 28.4 mm; the end view (*Back, looking from model -Z so the chamfered
# bottom face x = 0 sits on its right corners) stands left of the third-angle
# projected side view (*Left, looking from model -X directly at the chamfered
# face so both longitudinal chamfer edges show as solid lines across the .14
# length); the isometric sits right of the note row, clear of its text and of
# the title block (farm run 20261112T203156536Z: under the side view it sat on
# the note's end).
SHEET_SCALE = (8.0, 1.0)
VIEW_SCALE = (8, 1)
END_VIEW_ORIENTATION = "*Back"
SIDE_VIEW_ORIENTATION = "*Left"
FRONT_CENTER = (0.080, 0.190)
RIGHT_CENTER = (0.200, 0.190)
ISO_CENTER = (0.300, 0.120)
HALF_SIZE = SIZE * VIEW_SCALE[0] / 2000.0
HALF_LENGTH = LENGTH * VIEW_SCALE[0] / 2000.0
# The end view's height (model X, horizontal) above it, its width (model Y,
# vertical, on the unchamfered x = SIZE left edge in *Back) left of it with
# its value below the square; the side view's length under it. The bottom face
# (model x = 0) is the square's right side facing the projected *Left view:
# the chamfer's leg on its lower-right corner, its "2X / .010 X 45° / CLEARS
# TL-03 / KEYSEAT CORNERS" down-right of the square, clear of both the leg's
# right extension line and the side view further right (its longest line is
# about .041 wide; nearer than .024 the extension lines struck its text,
# machinist review of farm 20261129T184049144Z, rule 14).
WIDTH_TEXT_DROP = 0.012
WIDTH_LINE_OFFSET = 0.014
CHAMFER_RUN = 0.026
CHAMFER_DROP = 0.010
FRONT_KEEP = {
    "KeyHeight": (FRONT_CENTER[0], FRONT_CENTER[1] + HALF_SIZE + 0.012),
    "KeyWidth": (
        FRONT_CENTER[0] - HALF_SIZE - WIDTH_LINE_OFFSET,
        FRONT_CENTER[1] - HALF_SIZE - WIDTH_TEXT_DROP,
    ),
    "KeyChamfer": (
        FRONT_CENTER[0] + HALF_SIZE + CHAMFER_RUN,
        FRONT_CENTER[1] - HALF_SIZE - CHAMFER_DROP,
    ),
}
RIGHT_KEEP = {
    "CutLength": (RIGHT_CENTER[0], RIGHT_CENTER[1] - HALF_SIZE - 0.012),
}
NOTES_XY = (0.030, 0.120)

# Feature-export declarations (export_features; cad/docs/pipeline/
# features-travelers.md): what this sheet prints, in the part frame
# (build_dt_cone_gear_tl_arbor_key: the section on the Front Plane, height
# along +X from x = 0, width centred on y = 0; the length along +Z from the
# z = 0 end, the datum end the cut length runs from). The cut length takes the
# title block's .XX row. The section is the stock's (1/16") reference, its
# band the undersized key stock's as supplied (cone_land_key.KEY_STOCK_BAND,
# the material cell's "UNDERSIZED", the note's SECTION AS SUPPLIED). The
# declarations print nothing.
_P = DRAWING_PRECISION_BY_NAME
_SELF = "draw_dt_cone_gear_tl_arbor_key"
UNIT = part_drawing_unit(PART_STEM)
part_metadata(
    model_sources=("SIZE", "LENGTH"),
    precision_sources=("DRAWING_PRECISION", "DRAWING_PRECISION_BY_NAME"),
)
requirement(
    "datum_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, -1.0), 0.0),),
    requirements=("plane",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": 0.0}, ("LENGTH",)),
        "outward": ([0.0, 0.0, -1.0], ("LENGTH",)),
    },
)
requirement(
    "far_end",
    kind="face",
    faces=(PlanarFace((0.0, 0.0, 1.0), LENGTH),),
    requirements=("length",),
    fields={
        "plane": ({"frame": "model", "axis": "z", "value": LENGTH}, ("LENGTH",)),
        "outward": ([0.0, 0.0, 1.0], ("LENGTH",)),
        "length": (
            limits(LENGTH, _P["CutLength"], unit=UNIT),
            ("LENGTH", (_SELF, "UNIT"), (_SELF, "RIGHT_KEEP")),
        ),
        "length_nominal": (LENGTH, ("LENGTH",)),
        "length_from": ("datum_end", ((_SELF, "RIGHT_KEEP"),)),
    },
    precision={"length": _P["CutLength"]},
)
requirement(
    "section",
    kind="profile",
    faces=(
        PlanarFace((-1.0, 0.0, 0.0), 0.0),
        PlanarFace((1.0, 0.0, 0.0), SIZE),
        PlanarFace((0.0, -1.0, 0.0), SIZE / 2.0),
        PlanarFace((0.0, 1.0, 0.0), SIZE / 2.0),
    ),
    requirements=("size_ref", "stock"),
    fields={
        "size_ref": (
            SIZE,
            ("SIZE", "STOCK_FRACTION_DENOMINATOR", (_SELF, "FRONT_KEEP")),
        ),
        "stock": (limits(SIZE, 4, SIZE_BAND, unit=UNIT), ("SIZE", "SIZE_BAND")),
        "stock_nominal": (SIZE, ("SIZE",)),
        "extent_x": ([0.0, SIZE], ("SIZE",)),
        "extent_y": ([-SIZE / 2.0, SIZE / 2.0], ("SIZE",)),
    },
    precision={"size_ref": _P["KeyWidth"], "stock": _P["KeyWidth"]},
)
_S2 = 1.0 / 2.0**0.5
requirement(
    "bottom_chamfers",
    kind="profile",  # the flat_bar traveler adapter's kind for edge faces
    faces=(
        PlanarFace((-_S2, -_S2, 0.0), (SIZE / 2.0 - BOTTOM_CHAMFER) * _S2),
        PlanarFace((-_S2, _S2, 0.0), (SIZE / 2.0 - BOTTOM_CHAMFER) * _S2),
    ),
    requirements=("leg",),
    fields={
        "leg": (
            limits(BOTTOM_CHAMFER, _P["KeyChamfer"], unit=UNIT),
            ("BOTTOM_CHAMFER", (_SELF, "UNIT"), (_SELF, "FRONT_KEEP")),
        ),
        "leg_nominal": (BOTTOM_CHAMFER, ("BOTTOM_CHAMFER",)),
        "angle_deg": (45.0, ("BOTTOM_CHAMFER_SUFFIX",)),
        "edge_of": ("bottom_face", ("BOTTOM_CHAMFER",)),
        "count": (2, ("BOTTOM_CHAMFER_COUNT",)),
    },
    precision={"leg": _P["KeyChamfer"]},
)


def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source part is missing: {SOURCE}")

    check("open arbor key source", adapter.open_model(str(SOURCE)))
    read_required_properties(
        adapter.currentModel,
        (
            "Number",
            "Revision",
            "Title",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
        ),
        required=(
            "Number",
            "Material Specification",
            "Finish",
            "Quantity",
            "Manufacturing Notes",
        ),
    )
    drawing_model, _sheet = new_project_drawing(
        adapter,
        property_view=PART_STEM,
        scale=SHEET_SCALE,
        layout=SPEC.layout,
        unit=part_drawing_unit(PART_STEM),
    )
    stamp_drawing_summary(
        adapter,
        drawing_model,
        {
            0: "Keyed Cutting Arbor Key Drawing",
            1: "Harmonic Analyzer shop tooling drawing",
            2: "Harmonic Analyzer Project",
            3: "keyed arbor key; square key stock; cut to length; steel",
            4: "Generated from the project-owned ASME B drawing standard",
        },
    )

    front = place_view(
        adapter, str(SOURCE), END_VIEW_ORIENTATION, *FRONT_CENTER, scale=VIEW_SCALE
    )
    right = place_view(
        adapter, str(SOURCE), SIDE_VIEW_ORIENTATION, *RIGHT_CENTER, scale=VIEW_SCALE
    )
    iso = place_view(adapter, str(SOURCE), "*Isometric", *ISO_CENTER, scale=VIEW_SCALE)
    for view in (front, right, iso):
        set_hidden_lines_removed(adapter, view)

    section = curate_view_dimensions(
        adapter,
        front,
        keep=FRONT_KEEP,
        view_label="end",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    length = curate_view_dimensions(
        adapter,
        right,
        keep=RIGHT_KEEP,
        view_label="side",
        dimensions_by_feature=DRAWING_DIMENSIONS,
    )
    annotations = [*section, *length]
    assert_imported_precision(adapter, annotations, DRAWING_PRECISION_BY_NAME)
    set_dimension_callouts(
        adapter, section, {"KeyChamfer": BOTTOM_CHAMFER_COUNT}, location="above"
    )
    set_dimension_callouts(adapter, section, {"KeyChamfer": BOTTOM_CHAMFER_CLEARS})
    # The part authors the chamfer's " X 45°"; the sheet must carry it.
    (chamfer,) = [a for a in section if dimension_name(adapter, a) == "KeyChamfer"]
    chamfer_display = _early_bound(
        _early_bound(chamfer, "IAnnotation").GetSpecificAnnotation(),
        "IDisplayDimension",
    )
    if str(chamfer_display.GetText(2) or "") != BOTTOM_CHAMFER_SUFFIX:
        raise RuntimeError("the arbor key's chamfer lost its 45° suffix")
    for name, value_mm in STOCK_FRACTION_DIMENSIONS.items():
        matches = [a for a in section if dimension_name(adapter, a) == name]
        if len(matches) != 1:
            raise RuntimeError(f"expected one arbor key {name}, got {len(matches)}")
        supplier_reference_dimension(
            adapter,
            _early_bound(matches[0], "IAnnotation").GetSpecificAnnotation(),
            label=f"arbor key supplied {name}",
            units="in",
            precision=0,
            expected_mm=value_mm,
            presentation="length",
            fraction_denominator=STOCK_FRACTION_DENOMINATOR,
        )
    add_property_linked_note(adapter, "Manufacturing Notes", *NOTES_XY)
    return finalize_drawing(
        adapter,
        OUTPUTS,
        pdf_title="Keyed Cutting Arbor Key Drawing",
        scale=SHEET_SCALE,
        layout=SPEC.layout,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[PART_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))

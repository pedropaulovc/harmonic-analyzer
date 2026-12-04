r"""Build MHA-DT-01 alignment pinion drum (book ch. 25).

Long brass pinion spanning all 20 cylinder-gear stations to set sines/cosines
(p. 66). 32 teeth at 48DP PA20 (matching the cylinder train), cut with the
radially translated 26T stock #4 gap form. Separate Ø5/16 steel arbor
(``build_dt_pinion_arbor.py``, PR7 review item 14) bonds into the slip-fit
through-bore, riding the swing brackets with its integral grip head and
MHA-DT-15 crossrod.

Layout: Z axis, z = 0..6.06 in, Ø5/16 through-bore, built in the disengaged
rest state (ch. 30 / M6.8, p. 68). Half-pitch gap rotation puts a tooth crest
on +X.

``OutsideDiaReference`` (blanked Right-plane sketch, local +x = model -Z)
carries the banded tip diameter for the side view (``drawing-guidelines.md``
rule 11).

Dimensions: ``cad/DIMENSIONS.md`` "Chapter 25"; tooth count in
``cad/config/machine/alignment_pinion.yaml``.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_alignment_pinion.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _check import check
from _com import _early_bound, _read_member
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _drawing_dimension_insert import add_diametric_linear_dimension
from _feature_tree import feature_name_by_type, name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    blank_reference_sketches,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_precision import apply_drawing_precision
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _drawing_tolerances import set_dimension_bilateral_tolerance
from _simplified_part import save_simplified_part
from _fit_deviations import deviations
from _gear import build_stock_form_gear
from _part_pmi import author_part_pmi
from dt_alignment_pinion_spec import (
    BORE_DIA,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    FACE_WIDTH,
    FINISH,
    GEAR_DATA,
    ISOMETRIC_VIEW_NOTE,
    OUTSIDE_DIA,
    OUTSIDE_DIA_BAND,
    OUTSIDE_DIA_REFERENCE,
    REFERENCE_SKETCHES,
    STOCK_FORM,
    SURFACE_FINISHES,
    UNIT,
)

PART_NAME = "dt-alignment-pinion"
MATERIAL = "Brass"  # p.67: brass drum, same finish as the cylinder train

# Back face (machine z +68.75 before mechanism shift) clears the j = 19 gear
# face (+68.47) by 0.28 mm (ruling (c), #854, Appendix C). Bore matches
# separate steel arbor MHA-DT-22.

BORE_R = BORE_DIA / 2.0
# Sketch-only length of the tip-diameter witness stub (OutsideDiaReference).
_WITNESS_STUB_MM = 1.0


def build(adapter) -> dict[str, str]:
    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Global variables (Tools > Equations). Keep the mm suffix because the
    # document is in inches.
    set_global(adapter, "FaceWidth", f"{FACE_WIDTH}mm")
    set_global(adapter, "OutsideDia", f"{OUTSIDE_DIA}mm")
    set_global(adapter, "BoreDia", f"{BORE_DIA}mm")

    drive_jobs: list[tuple[str, str]] = []

    disc = build_stock_form_gear(adapter, STOCK_FORM, FACE_WIDTH)
    v_gear = disc.volume
    blank_name = feature_name_by_type(adapter, "Extrusion")
    if not blank_name:
        raise RuntimeError("alignment-pinion gear blank extrusion is missing")
    blank = _early_bound(
        _early_bound(adapter.currentModel, "IPartDoc").FeatureByName(blank_name),
        "IFeature",
    )
    raw_profile = _read_member(blank, "GetFirstSubFeature")
    if raw_profile is None:
        raise RuntimeError("alignment-pinion gear blank profile is missing")
    profile = _early_bound(raw_profile, "IFeature")
    blank.Name = "GearBlank"
    profile.Name = "GearBlankProfile"
    if str(blank.Name) != "GearBlank" or str(profile.Name) != "GearBlankProfile":
        raise RuntimeError("alignment-pinion gear blank feature names did not persist")
    drive_jobs += [
        (name_dimensions(adapter, "GearBlank", ["FaceWidth"])[0], '"FaceWidth"'),
        (
            name_dimensions(adapter, "GearBlankProfile", ["OutsideDia"])[0],
            '"OutsideDia"',
        ),
    ]

    # Arbor through-bore: the separate steel Ø5/16 arbor slides through by hand
    # for the assembly bond; on-axis circle, mid-plane cut spanning the drum.
    from solidworks_mcp.adapters.base import ExtrusionParameters

    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter, 0.0, 0.0, BORE_R, "arbor bore", dims=bore,
        names=("ArborBoreCx", "ArborBoreCz", "ArborBoreDia"),
        drives=(None, None, '"BoreDia"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "ArborBoreProfile")
    drive_jobs += bore.apply(adapter, "ArborBoreProfile")
    check(
        "cut arbor bore",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.5 * FACE_WIDTH, both_directions=True)
        ),
    )
    name_last_feature(adapter, "ArborBore")
    v_bore = math.pi * BORE_R**2 * FACE_WIDTH
    expected = v_gear - v_bore
    volume_check(adapter, "arbor bore", expected, 0.02 * v_bore)

    _add_outside_dia_reference(adapter, drive_jobs)
    # Axis1 (Top x Right, created by build_stock_form_gear) is the pinion spin
    # axis for the p2 swing group in build_dt_drive_train_assembly.

    # Apply deferred equations and verify volume is unchanged.
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven alignment pinion (equations neutral)", expected, 0.02 * v_bore
    )
    # Author tip-OD bilateral tolerance (+.000/-.004) on the side-view witness
    # (Codex P1 on #1647). Bore prints 5/16 drill bare (owner ruling 2026-11-24,
    # fit audit Q13; MHA-DT-22 bond lands are turned to fit).
    set_dimension_bilateral_tolerance(
        adapter,
        "OutsideDiaReference",
        "OutsideDia",
        *deviations(OUTSIDE_DIA_BAND),
        places=DRAWING_PRECISION[OUTSIDE_DIA_REFERENCE]["OutsideDia"],
        display_unit=UNIT,
    )
    apply_drawing_precision(adapter, DRAWING_PRECISION)

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)

    # Mark the native blank, face and matched bore controls, then stamp the
    # title-block and gear-data properties consumed by the drawing.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Finish": FINISH,
            "Gear Data": GEAR_DATA,
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    blank_reference_sketches(adapter, REFERENCE_SKETCHES)
    return save_simplified_part(adapter, PART_NAME, disc.tooth_features)


def _add_outside_dia_reference(
    adapter, drive_jobs: list[tuple[str, str]]
) -> None:
    """Hidden Right-plane witness of the tip diameter for the side view.

    An axis centerline over the drum length and a short construction stub on
    the +Y tooth tips at the front face; the doubled centerline-to-stub
    dimension is the printed tip diameter, driven by the same ``OutsideDia``
    global as the blank.  The stub stays short because the side view shows
    this sketch, and a full-length witness printed as a stray centreline over
    the top outline (machinist review r5 of 6d23cf234, minor).
    """
    radius = OUTSIDE_DIA / 2.0
    ref = SketchDims()
    check("create_sketch outside-dia reference", adapter.create_sketch("Right"))
    # Inference suppressed: the witness lies on the +Y tooth-tip edge.
    set_sketch_direct_db(adapter, True)
    axis = check(
        "outside-dia reference axis",
        adapter.add_centerline(0.0, 0.0, -FACE_WIDTH, 0.0),
    )
    witness = check(
        "outside-dia witness stub",
        adapter.add_line(0.0, radius, -_WITNESS_STUB_MM, radius),
    )
    set_sketch_direct_db(adapter, False)
    segment = _early_bound(adapter._sketch_entities[witness], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError("outside-dia witness failed to become construction geometry")
    for label, line in (("axis", axis), ("witness", witness)):
        check(
            f"outside-dia reference {label} horizontal",
            adapter.add_sketch_constraint(line, None, "horizontal"),
        )
    check(
        "outside-dia reference axis starts at the front face",
        adapter.add_sketch_constraint(f"{axis}.start", "origin", "coincident"),
    )
    check(
        "outside-dia witness starts at the front face",
        adapter.add_sketch_constraint(
            f"{witness}.start", "origin", "vertical_points"
        ),
    )
    dimension_between(
        adapter,
        f"{axis}.start",
        f"{axis}.end",
        "horizontal_distance",
        FACE_WIDTH,
        "outside-dia reference span",
    )
    ref.record("WitnessSpan", '"FaceWidth"')
    # The stub's length only defines the sketch: auto-named, unmarked.
    dimension_between(
        adapter,
        f"{witness}.start",
        f"{witness}.end",
        "horizontal_distance",
        _WITNESS_STUB_MM,
        "outside-dia witness stub length",
    )
    ref.record(None, None)
    # Dimension centerline to witness start point (per build_dt_crank_pinion);
    # picking the construction line produced a plain linear dim (farm r3 4e0aa5d74).
    add_diametric_linear_dimension(
        adapter,
        axis,
        f"{witness}.start",
        (-FACE_WIDTH / 2.0, radius + 5.0),
        "OutsideDia",
    )
    ref.record("OutsideDia", '"OutsideDia"')
    ensure_fully_defined(adapter, "outside-dia reference sketch")
    check("exit_sketch outside-dia reference", adapter.exit_sketch())
    name_last_feature(adapter, OUTSIDE_DIA_REFERENCE)
    drive_jobs += ref.apply(adapter, OUTSIDE_DIA_REFERENCE)


if __name__ == "__main__":
    sys.exit(run_build(build))

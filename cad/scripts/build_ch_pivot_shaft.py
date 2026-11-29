r"""Reproduction script: rocker pivot shaft (MHA-CH-05; book ch. 14 / ch. 17; 1 used).

Plain Ø.250 steel rod carrying the 20 rocker arms at machine (x, y) = (72.9,
253.8), held by the two pivot brackets. The arms float on the shaft, each
located along the bank by its connecting rod (#3114), so no hub bears on an ear
and nothing preloads the bank (``rocker_bank_layout``). The cylinder spans both
ears' outer faces with .06 proud domed ends (ch14 page002_img07). An
MHA-CH-VN-53 #4-40 cup-point set screw drops through each ear apex onto an
in-line +Y milled flat.

Layout: axis along Z, origin on the axis at the north cylinder end, body
running toward -Z. A Right-plane half-profile (sketch +u -> model -Z, +v ->
model Y) revolves the body so diameter imports into the side view
(drawing-guidelines.md rule 11, pinion-pivot-shaft crown idiom). One
Right-plane cut (``FlatProfile``, cone-gear-shaft flat idiom) produces both
flats and carries their length, across-flat, end stations, and a tip-to-tip
construction axis for overall length.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_ch_pivot_shaft.py
"""

from __future__ import annotations

import math
import sys

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _com import _early_bound
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _part_pmi import author_part_pmi
from _part_properties import part_drawing_unit
from ch_pivot_shaft_spec import (
    DOME_HEIGHT,
    DOME_SPHERE_RADIUS,
    DRAWING_DIMENSIONS,
    DRAWING_NOTES,
    DRAWING_PRECISION,
    FLAT_AF,
    FLAT_DEPTH,
    FLAT_LENGTH,
    FLAT_TIP_STATION,
    ISOMETRIC_VIEW_NOTE,
    NORTH_FLAT_STATION,
    SHAFT_DIA,
    SURFACE_FINISHES,
    V_DOME,
    V_FLAT,
)
from rocker_bank_layout import PIVOT_SHAFT_FLAT_STATIONS, PIVOT_SHAFT_LENGTH

PART_NAME = "ch-pivot-shaft"
MATERIAL = "Plain Carbon Steel"  # see _appearance.apply_material docstring

SHAFT_R = SHAFT_DIA / 2.0
SHAFT_LENGTH = PIVOT_SHAFT_LENGTH  # the cylinder: the overall length less both domes
V_BODY = math.pi * SHAFT_R**2 * SHAFT_LENGTH
# Flat centres from the north cylinder end (sketch u), checked against the
# layout; each flat is dimensioned from its nearest tip.
FLAT_STATIONS = (SHAFT_LENGTH - NORTH_FLAT_STATION, NORTH_FLAT_STATION)
if any(
    abs(built - laid) > 1e-6
    for built, laid in zip(FLAT_STATIONS, PIVOT_SHAFT_FLAT_STATIONS, strict=True)
):
    raise AssertionError(
        f"flat stations {FLAT_STATIONS} != layout {PIVOT_SHAFT_FLAT_STATIONS}"
    )


def _shaft_profile(adapter) -> list[tuple[str, str]]:
    """The plain half-profile, revolved into the body. The printed diameter
    and the cylinder's length (the overall length less both domes) are its
    driving dimensions."""
    from solidworks_mcp.adapters.base import RevolveParameters

    dims = SketchDims()
    check("create_sketch shaft", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "shaft axis centerline",
        adapter.add_centerline(0.0, 0.0, SHAFT_LENGTH, 0.0),
    )
    points = [
        (0.0, 0.0),
        (0.0, SHAFT_R),
        (SHAFT_LENGTH, SHAFT_R),
        (SHAFT_LENGTH, 0.0),
    ]
    lines = add_line_chain(adapter, points)
    set_sketch_direct_db(adapter, False)
    n = len(lines)
    for i, line in enumerate(lines):
        (_, v1), (_, v2) = points[i], points[(i + 1) % n]
        direction = "horizontal" if v1 == v2 else "vertical"
        check(
            f"shaft {direction} {line}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    body = lines[1]
    dimension_between(
        adapter,
        f"{body}.start",
        f"{body}.end",
        "horizontal_distance",
        SHAFT_LENGTH,
        "shaft ShaftLength",
    )
    dims.record("ShaftLength", '"ShaftLength"')
    add_diametric_linear_dimension(
        adapter, axis, body, (SHAFT_LENGTH / 2.0, SHAFT_R + 5.0), "ShaftDia"
    )
    dims.record("ShaftDia", '"ShaftDia"')
    anchor_point_to_origin(adapter, f"{lines[0]}.start", 0.0, 0.0, "shaft anchor")
    ensure_fully_defined(adapter, "shaft sketch")
    check("exit_sketch shaft", adapter.exit_sketch())
    name_last_feature(adapter, "ShaftProfile")
    drive_jobs = dims.apply(adapter, "ShaftProfile")
    check("revolve shaft", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Shaft")
    return drive_jobs


def _as_construction(adapter, entity_id: str) -> None:
    """Make a registered sketch line construction-only and prove the flag."""
    segment = _early_bound(adapter._sketch_entities[entity_id], "ISketchSegment")
    segment.ConstructionGeometry = True
    if not bool(segment.ConstructionGeometry):
        raise RuntimeError(f"{entity_id} did not take the construction flag")


def _flats(adapter) -> list[tuple[str, str]]:
    """Cut both set-screw flats in one Right-plane mid-plane cut
    (``build_dt_cone_gear_shaft`` idiom, sketched in the side view so flat dims
    import there). Each rectangle's inner edge sits at v = SHAFT_R - FLAT_DEPTH
    (model +Y) with 1 mm overrun on the other three edges. Construction lines
    carry across-flat ``FlatAF`` (from v = -SHAFT_R to flat midpoint) and
    overall tip-to-tip length (anchoring each flat station to its own tip)."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    offset = SHAFT_R - FLAT_DEPTH
    reach = SHAFT_R + 1.0
    overall = SHAFT_LENGTH + 2.0 * DOME_HEIGHT
    dims = SketchDims()
    check("create_sketch flats", adapter.create_sketch("Right"))
    # Tip to tip on the axis. Off the inference engine: both ends lie on the
    # domes' apex vertices, which a snapped relation would over-define.
    set_sketch_direct_db(adapter, True)
    axis = check(
        "flats tip-to-tip axis",
        adapter.add_centerline(-DOME_HEIGHT, 0.0, SHAFT_LENGTH + DOME_HEIGHT, 0.0),
    )
    set_sketch_direct_db(adapter, False)
    check(
        "flats axis horizontal",
        adapter.add_sketch_constraint(axis, None, "horizontal"),
    )
    check(
        "flats axis on the shaft axis",
        adapter.add_sketch_constraint(
            f"{axis}.start", "origin", "horizontal_points"
        ),
    )
    dimension_between(
        adapter,
        f"{axis}.start",
        "origin",
        "horizontal_distance",
        DOME_HEIGHT,
        "flats north tip",
    )
    dims.record("NorthTip", '"DomeHeight"')
    dimension_between(
        adapter,
        f"{axis}.start",
        f"{axis}.end",
        "horizontal_distance",
        overall,
        "flats overall length",
    )
    dims.record("OverallLength", '"ShaftLength" + 2 * "DomeHeight"')
    drawn = []
    for tag, station in zip(("South", "North"), FLAT_STATIONS, strict=True):
        u0, u1 = station - FLAT_LENGTH / 2.0, station + FLAT_LENGTH / 2.0
        flat, end, top, start = add_line_chain(
            adapter, [(u0, offset), (u1, offset), (u1, reach), (u0, reach)]
        )
        for edge, direction in (
            (flat, "horizontal"),
            (end, "vertical"),
            (top, "horizontal"),
            (start, "vertical"),
        ):
            check(
                f"{tag} flat {direction} {edge}",
                adapter.add_sketch_constraint(edge, None, direction),
            )
        (across,) = add_line_chain(
            adapter, [(station, -SHAFT_R), (station, offset)], close=False
        )
        _as_construction(adapter, across)
        check(
            f"{tag} flat across-flat vertical",
            adapter.add_sketch_constraint(across, None, "vertical"),
        )
        check(
            f"{tag} flat across-flat meets the flat",
            adapter.add_sketch_constraint(f"{across}.end", flat, "midpoint"),
        )
        drawn.append((tag, flat, end, across))
    for tag, flat, end, across in drawn:
        north = tag == "North"
        dimension_between(
            adapter,
            f"{flat}.start",
            f"{flat}.end",
            "horizontal_distance",
            FLAT_LENGTH,
            f"{tag} flat length",
        )
        dims.record("FlatLength" if north else "SouthFlatLength", '"FlatLength"')
        dimension_between(
            adapter,
            f"{end}.start",
            f"{end}.end",
            "vertical_distance",
            reach - offset,
            f"{tag} flat reach",
        )
        dims.record(f"{tag}FlatReach")
        dimension_between(
            adapter,
            f"{across}.start",
            "origin",
            "vertical_distance",
            SHAFT_R,
            f"{tag} flat far side",
        )
        dims.record(f"{tag}FarSide", '"ShaftDia" / 2')
        dimension_between(
            adapter,
            f"{across}.start",
            f"{across}.end",
            "vertical_distance",
            FLAT_AF,
            f"{tag} flat across flat",
        )
        dims.record("FlatAF" if north else "SouthFlatAF", '"FlatAF"')
        tip = f"{axis}.start" if north else f"{axis}.end"
        dimension_between(
            adapter,
            f"{across}.end",
            tip,
            "horizontal_distance",
            FLAT_TIP_STATION,
            f"{tag} flat station",
        )
        dims.record("FlatStation" if north else "SouthFlatStation", '"FlatStation"')
    ensure_fully_defined(adapter, "flats sketch")
    check("exit_sketch flats", adapter.exit_sketch())
    name_last_feature(adapter, "FlatProfile")
    drive_jobs = dims.apply(adapter, "FlatProfile")
    check(
        "cut flats",
        adapter.create_cut_extrude(
            ExtrusionParameters(depth=2.0 * reach, both_directions=True)
        ),
    )
    name_last_feature(adapter, "Flats")
    return drive_jobs


def _dome(adapter, tag: str, u_end: float, sign: float) -> list[tuple[str, str]]:
    """Revolve one spherical crown DOME_HEIGHT proud of the end face at
    ``u_end`` (``sign`` -1 north toward -u; +1 south), following
    ``build_dt_pinion_pivot_shaft``'s cap idiom: radial base, rim-to-apex arc,
    and on-axis close line (revolve axis)."""
    from solidworks_mcp.adapters.base import RevolveParameters

    u_apex = u_end + sign * DOME_HEIGHT
    u_centre = u_end - sign * (DOME_SPHERE_RADIUS - DOME_HEIGHT)
    name = f"{tag}CapProfile"
    dims = SketchDims()
    check(f"create_sketch {name}", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    check(
        f"{name} centerline",
        adapter.add_centerline(u_end, 0.0, u_apex, 0.0),
    )
    base = check(f"{name} base", adapter.add_line(u_end, 0.0, u_end, SHAFT_R))
    # add_arc sweeps CCW p1 -> p2: the outward lobe runs rim -> apex at the
    # north end (crown toward -u) and apex -> rim at the south end.
    rim, apex = (u_end, SHAFT_R), (u_apex, 0.0)
    p1, p2 = (rim, apex) if sign < 0 else (apex, rim)
    arc = check(
        f"{name} arc",
        adapter.add_arc(u_centre, 0.0, p1[0], p1[1], p2[0], p2[1]),
    )
    close = check(f"{name} close", adapter.add_line(u_apex, 0.0, u_end, 0.0))
    set_sketch_direct_db(adapter, False)
    check(
        f"{name} base vertical",
        adapter.add_sketch_constraint(base, None, "vertical"),
    )
    check(
        f"{name} close horizontal",
        adapter.add_sketch_constraint(close, None, "horizontal"),
    )
    dimension_between(
        adapter, f"{base}.end", "origin", "vertical_distance", SHAFT_R, f"{name} rim"
    )
    dims.record("Rim", '"ShaftDia" / 2')
    dimension_between(
        adapter,
        f"{close}.start",
        f"{close}.end",
        "horizontal_distance",
        DOME_HEIGHT,
        f"{name} height",
    )
    dims.record("DomeHeight" if sign < 0 else "SouthDomeHeight", '"DomeHeight"')
    if u_end:
        check(
            f"{name} on axis",
            adapter.add_sketch_constraint(
                f"{base}.start", "origin", "horizontal_points"
            ),
        )
        dimension_between(
            adapter,
            f"{base}.start",
            "origin",
            "horizontal_distance",
            u_end,
            f"{name} station",
        )
        dims.record("Station", '"ShaftLength"')
    else:
        check(
            f"{name} station",
            adapter.add_sketch_constraint(
                f"{base}.start", "origin", "coincident"
            ),
        )
    check(
        f"{name} radius",
        adapter.add_sketch_dimension(arc, None, "radial", DOME_SPHERE_RADIUS),
    )
    dims.record(
        "Radius",
        '("ShaftDia" / 2 * "ShaftDia" / 2 + "DomeHeight" * "DomeHeight") / (2 * "DomeHeight")',
    )
    ensure_fully_defined(adapter, f"{name} sketch")
    check(f"exit_sketch {name}", adapter.exit_sketch())
    name_last_feature(adapter, name)
    drive_jobs = dims.apply(adapter, name)
    check(
        f"revolve {tag} cap",
        adapter.create_revolve(RevolveParameters(angle=360.0)),
    )
    name_last_feature(adapter, f"{tag}Cap")
    return drive_jobs


def build(adapter) -> dict[str, str]:
    check("create_part", adapter.create_part())
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable globals (Tools > Equations). The mm suffix is required because
    # this is an inch document and bare numbers evaluate in inches.
    set_global(adapter, "ShaftDia", f"{SHAFT_DIA}mm")
    set_global(adapter, "ShaftLength", f"{SHAFT_LENGTH}mm")
    set_global(adapter, "DomeHeight", f"{DOME_HEIGHT}mm")
    set_global(adapter, "FlatLength", f"{FLAT_LENGTH}mm")
    set_global(adapter, "FlatAF", f"{FLAT_AF}mm")
    set_global(adapter, "FlatStation", f"{FLAT_TIP_STATION}mm")

    drive_jobs = _shaft_profile(adapter)
    volume = volume_check(adapter, "shaft", V_BODY, 0.005 * V_BODY)
    drive_jobs += _dome(adapter, "North", 0.0, -1.0)
    volume = volume_check(adapter, "north dome", volume + V_DOME, 0.03 * V_DOME)
    drive_jobs += _dome(adapter, "South", SHAFT_LENGTH, 1.0)
    volume = volume_check(adapter, "south dome", volume + V_DOME, 0.03 * V_DOME)
    drive_jobs += _flats(adapter)
    volume = volume_check(
        adapter, "set-screw flats", volume - 2.0 * V_FLAT, 0.05 * V_FLAT
    )

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven shaft (equations neutral)", volume, 0.005 * volume
    )

    # The rockers ride this axis by name.  A point on the O.D. is a
    # view-dependent pick that grazes the silhouette in the standard views,
    # where the rocker and ear bores' edges sit 0.075 mm off it (#916).
    name_bore_axis(adapter, "Right Plane", 0.0, "Top Plane", 0.0, "shaft axis")
    name_last_feature(adapter, "shaft axis")

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    # ShaftDia carries no band: bought ground rod prints as stock
    # (draw_ch_pivot_shaft, drawing-guidelines.md rule 4).
    # Decimal places are owned by the model dimensions.
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {
            "Manufacturing Notes": DRAWING_NOTES,
            "Isometric View Note": ISOMETRIC_VIEW_NOTE,
        },
    )
    return save_part_and_images(adapter, PART_NAME)


if __name__ == "__main__":
    sys.exit(run_build(build))

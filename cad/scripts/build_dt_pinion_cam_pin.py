r"""Reproduction script: pinion cam-follower pin (book ch. 25; 2 used).

The bright stud pressed into each swing strap's WEST EDGE just below the
pivot bore (PR8; ``page001_img01`` back-tail close-up), protruding west
over the lift rod where it RESTS ON the eccentric cam collar
(build_dt_pinion_cam.py) from above. Turning the lever spins the rod +
cams; the rising OD lifts this pin -- 15 west of the pivot at pivot-ish
height, so the lift rotates the strap east into mesh. The return spring
(build_dt_pinion_spring.py) parks it back disengaged. PR5's Ø3 through-pin
in a tail cross-bore is retired: the photo reads a fatter (~Ø4-5) stud
at the pivot's height band, and a blind edge seat is the only geometry
that clears the Ø6.35 pivot bore there.

Layout: axis Z, root (seated) end at the ORIGIN, z 0..15: 4.0 presses
into the strap's blind edge bore, 13 proud after the v2 linkage closure; domed outer end (sagitta
0.8, the rod-end crown idiom). Axisymmetric about its local x = 0.  Shank and
crown are both Right-plane half-profiles (sketch u = -z), so the diameter,
length and crown radius all import into the *Right side view, where the pin
lies as it is turned (drawing-guidelines.md rule 11 (turned parts read like the lathe); machinist review of 7f7fc1717).

Dimensions: cad/config/dimensions.yaml "Chapter 25".

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_pinion_cam_pin.py
"""

from __future__ import annotations

import math
import sys

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import report_mass_properties, volume_check
from _part_properties import part_drawing_unit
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
from _drawing_marks import apply_drawing_properties, clear_dimensions_for_drawing, mark_dimensions_for_drawing
from _part_pmi import author_part_pmi
from _saved_part_guard import require_saved_drawing_properties
from dt_pinion_cam_pin_spec import (
    CAP_SAG,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    END_A_CHAMFER,
    ISOMETRIC_VIEW_NOTE,
    OVERALL_LEN,
    PIN_DIA,
    PIN_LEN,
    SURFACE_FINISHES,
)

PART_NAME = "dt-pinion-cam-pin"
MATERIAL = "Plain Carbon Steel"  # bright steel, like the rods it works with
_SAVED_DRAWING_PROPERTIES = (
    "Number",
    "Material Specification",
    "Finish",
    "Quantity",
    "Isometric View Note",
)

PIN_R = PIN_DIA / 2.0
CAP_R = (PIN_R**2 + CAP_SAG**2) / (2.0 * CAP_SAG)  # 3.048, .12
V_CAP = math.pi * CAP_SAG**2 * (3.0 * CAP_R - CAP_SAG) / 3.0
V_PIN = math.pi * PIN_R**2 * PIN_LEN
# End A's 45 deg chamfer (owner audit 2026-11-29): a triangle of legs
# END_A_CHAMFER revolved about the axis at its centroid's radius.
V_END_A_CHAMFER = math.pi * END_A_CHAMFER**2 * (PIN_R - END_A_CHAMFER / 3.0)


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable knobs (Tools > Equations). The mm suffix is load-bearing (INCH
    # document; the equation manager reads bare numbers in document units).
    set_global(adapter, "PinDia", f"{PIN_DIA}mm")
    set_global(adapter, "PinLen", f"{PIN_LEN}mm")
    set_global(adapter, "CapSag", f"{CAP_SAG}mm")

    drive_jobs: list[tuple[str, str]] = []

    # Shank half-profile on the Right plane (sketch u -> model -Z, v -> model
    # Y; the crank-pinion-pin idiom): the axis centerline from the seated end
    # at the origin to the crown root, and the rectangle above it.  Its
    # diameter, a doubled centerline-to-outline dim, imports into the *Right
    # side view; its length to the crown root drives the shank but does not
    # print (the cap sketch's apex station is the print's length).
    pin = SketchDims()
    check("create_sketch pin", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    axis = check("axis centerline", adapter.add_centerline(0.0, 0.0, -PIN_LEN, 0.0))
    profile_pts = [(0.0, 0.0), (0.0, PIN_R), (-PIN_LEN, PIN_R), (-PIN_LEN, 0.0)]
    profile_lines = add_line_chain(adapter, profile_pts)
    set_sketch_direct_db(adapter, False)
    n = len(profile_lines)
    for i, line in enumerate(profile_lines):
        (_, y1), (_, y2) = profile_pts[i], profile_pts[(i + 1) % n]
        direction = "horizontal" if y1 == y2 else "vertical"
        check(
            f"pin {direction} {line}",
            adapter.add_sketch_constraint(line, None, direction),
        )
    outline = profile_lines[1]
    dimension_between(
        adapter,
        f"{outline}.start",
        f"{outline}.end",
        "horizontal_distance",
        PIN_LEN,
        "pin Depth",
    )
    pin.record("Depth", '"PinLen"')
    add_diametric_linear_dimension(
        adapter, axis, outline, (-PIN_LEN / 4.0, PIN_R + 4.0), "PinDia"
    )
    pin.record("PinDia", '"PinDia"')
    anchor_point_to_origin(
        adapter, f"{profile_lines[0]}.start", 0.0, 0.0, "pin seated end"
    )
    ensure_fully_defined(adapter, "pin sketch")
    check("exit_sketch pin", adapter.exit_sketch())
    name_last_feature(adapter, "PinProfile")
    drive_jobs += pin.apply(adapter, "PinProfile")
    check("revolve pin", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Pin")
    volume = volume_check(adapter, "pin", V_PIN, 0.005 * V_PIN)

    # End A's edge, chamfered END_A_CHAMFER x 45 (end A bottoms on MHA-DT-14's
    # seat floor, whose corners print R.008 MAX): picked on the seated end's
    # rim, at the top of the O.D.
    check(
        "chamfer end A's edge",
        adapter.add_chamfer(END_A_CHAMFER, [[0.0, PIN_R, 0.0]]),
    )
    name_last_feature(adapter, "EndAChamfer")
    volume = volume_check(
        adapter, "end A chamfer", volume - V_END_A_CHAMFER, 0.2 * V_END_A_CHAMFER
    )

    # Domed outer end on the same Right plane (the MHA-DT-17 back-cap idiom;
    # rim -> apex is the minor CCW lobe at a +Z end, u = -z).
    u_base, u_apex = -PIN_LEN, -(PIN_LEN + CAP_SAG)
    u_centre = -(PIN_LEN + CAP_SAG - CAP_R)
    cap = SketchDims()
    check("create_sketch cap", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    check("cap centerline", adapter.add_centerline(u_base, 0.0, u_apex, 0.0))
    base = check("cap base", adapter.add_line(u_base, 0.0, u_base, PIN_R))
    arc = check(
        "cap arc",
        adapter.add_arc(u_centre, 0.0, u_base, PIN_R, u_apex, 0.0),
    )
    close = check("cap close", adapter.add_line(u_apex, 0.0, u_base, 0.0))
    set_sketch_direct_db(adapter, False)
    check(
        "cap base vertical",
        adapter.add_sketch_constraint(base, None, "vertical"),
    )
    check(
        "cap close horizontal",
        adapter.add_sketch_constraint(close, None, "horizontal"),
    )
    check(
        "cap rim reach",
        adapter.add_sketch_dimension(
            f"{base}.end", "origin", "vertical_distance", PIN_R
        ),
    )
    cap.record("CapRim", '"PinDia" / 2')
    check(
        "cap sagitta",
        adapter.add_sketch_dimension(
            f"{close}.start", f"{close}.end", "horizontal_distance", CAP_SAG
        ),
    )
    cap.record("CapSagDim", '"CapSag"')
    check(
        "cap on axis",
        adapter.add_sketch_constraint(
            f"{base}.start", "origin", "horizontal_points"
        ),
    )
    # The apex's station from the seated end is the print's length, the
    # faced overall (dt_pinion_cam_pin_geometry.OVERALL_LEN); the crown
    # root's station follows from it and the sagitta.
    check(
        "cap apex station",
        adapter.add_sketch_dimension(
            f"{close}.start", "origin", "horizontal_distance", OVERALL_LEN
        ),
    )
    cap.record("Overall", '"PinLen" + "CapSag"')
    check(
        "cap radius",
        adapter.add_sketch_dimension(arc, None, "radial", CAP_R),
    )
    cap.record(
        "CapR",
        '("PinDia" / 2 * "PinDia" / 2 + "CapSag" * "CapSag") / (2 * "CapSag")',
    )
    ensure_fully_defined(adapter, "cap sketch")
    check("exit_sketch cap", adapter.exit_sketch())
    name_last_feature(adapter, "CapProfile")
    drive_jobs += cap.apply(adapter, "CapProfile")
    check("revolve cap", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Cap")
    volume = volume_check(adapter, "cap", volume + V_CAP, 0.03 * V_CAP)

    # Named central axis (Axis1): mates coaxial to the strap's blind edge-bore
    # axis in the assembly, riding the p2 swing group.
    name_bore_axis(adapter, "Right Plane", 0.0, "Top Plane", 0.0, "pin axis")

    # Deferred drive equations, then re-check neutrality (each evaluates to the
    # as-built value, so the geometry must not move).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    volume_check(adapter, "driven pin (equations neutral)", volume, 0.005 * V_PIN)

    # Manufacturing drawing support: mark exactly the print's dimensions and
    # stamp the make-critical title-block properties.  No dimension carries a
    # band: the shank is the drill rod as supplied, printed REF with its stock
    # (machinist review r1, farm run 20261124T110807008Z), and the length and
    # crown radius take the title block's .XX (dt_pinion_cam_pin_spec).
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Isometric View Note": ISOMETRIC_VIEW_NOTE},
    )
    artefacts = save_part_and_images(adapter, PART_NAME)
    require_saved_drawing_properties(adapter, _SAVED_DRAWING_PROPERTIES)
    return artefacts


if __name__ == "__main__":
    sys.exit(run_build(build))

r"""Build MHA-PD-23, the transgear pin (R9-68).

The steel pin the disc cluster runs on, bonded into the MHA-PD-18 arm from
the rear (owner ruling 2026-11-24, fit audit question 4) and carrying the
MHA-PD-29 front nut on its #4-40 tail (owner ruling 2026-11-30, #3902,
design F).  Dimensions and the derived fit facts live in
``pd_transgear_pin_spec``.

Layout: one stepped revolve about local +Z on the Right plane, origin at the
head's underside (the seat on the arm's rear face, the Front Plane).  From
the rear: the Ø.20 head land, the Ø.125 turned shank (its length in the arm
bonded, the rest the journal) to the tail's shoulder at
``TAIL_SHOULDER_STATION``, then the Ø.112 tail, die-cut #4-40 (a cosmetic
thread from the tip back to the die's runout).  The two spherical ends are
separate revolves on the same plane.  ``Axis1`` serves the assembly mates.
#290: the part saves in inch units (the row's ``drawing_unit``); its
globals stay millimetre values.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_pd_transgear_pin.py
"""

from __future__ import annotations

import math
import sys
from enum import Enum

from _appearance import POLISHED_STEEL, apply_color, apply_material
from _bore_axis import name_bore_axis
from _check import check
from _dimensions import drive_dimension, name_dimensions, set_global
from _document_units import apply_package_model_units
from _feature_tree import name_last_feature
from _part_checks import bbox_extent_check, report_mass_properties, volume_check
from _part_properties import part_drawing_unit
from _part_save import save_part_and_images
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _drawing_dimension_insert import add_diametric_linear_dimension
from _drawing_precision import _named_dimensions, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _limit_tolerance import set_limits
from _part_pmi import author_part_pmi
import pd_transgear_pin_callouts as callouts
from pd_transgear_pin_callouts import DRAWING_NOTES
from pd_transgear_pin_spec import (
    DIA,
    DRAWING_DIMENSIONS,
    DRAWING_PRECISION,
    HEAD_DIA,
    HEAD_DOME_R,
    HEAD_DOME_SAG,
    HEAD_LAND,
    ISOMETRIC_VIEW_NOTE,
    OVERALL_LENGTH,
    SEAT_FILLET_R,
    SURFACE_FINISHES,
    TAIL_DIA,
    TAIL_SHOULDER_STATION,
    TAIL_THREAD,
    TAIL_THREAD_RUNOUT,
    TIP_DOME_R,
    TIP_DOME_R_LIMITS,
    TIP_DOME_SAG,
    TIP_STATION,
    UNIT,
)

PART_NAME = "pd-transgear-pin"
MATERIAL = "Plain Carbon Steel"  # 1018/12L14/1215 (the registry row names it)

R_HEAD = HEAD_DIA / 2.0
R_SHANK = DIA / 2.0
R_TAIL = TAIL_DIA / 2.0
# The tail's end face, where the tip dome meets it.
TIP_ROOT_STATION = TIP_STATION - TIP_DOME_SAG

V_PROFILE = math.pi * (
    R_HEAD**2 * HEAD_LAND
    + R_SHANK**2 * TAIL_SHOULDER_STATION
    + R_TAIL**2 * (TIP_ROOT_STATION - TAIL_SHOULDER_STATION)
)


def _cap_volume(sag: float, sphere_r: float) -> float:
    """Spherical cap of height ``sag`` on a sphere of radius ``sphere_r``."""
    return math.pi * sag**2 * (3.0 * sphere_r - sag) / 3.0


V_HEAD_DOME = _cap_volume(HEAD_DOME_SAG, HEAD_DOME_R)
V_TIP_DOME = _cap_volume(TIP_DOME_SAG, TIP_DOME_R)
# Pappus: the seat root's spandrel r^2 (1 - pi/4), its centroid
# r (10 - 3 pi) / (3 (4 - pi)) out from the shank, revolved about the axis.
V_SEAT_FILLET = (
    2.0
    * math.pi
    * (R_SHANK + SEAT_FILLET_R * (10.0 - 3.0 * math.pi) / (3.0 * (4.0 - math.pi)))
    * SEAT_FILLET_R**2
    * (1.0 - math.pi / 4.0)
)
V_TOTAL = V_PROFILE + V_HEAD_DOME + V_TIP_DOME + V_SEAT_FILLET


class StationAnchor(Enum):
    """Which dome point ``<prefix>DomeZ`` stations from the head seat."""

    BASE = "base"  # the dome's base, on its land's end face
    APEX = "apex"  # the dome's apex: the one point the shop can pick up


def author_dimension_callouts(adapter) -> None:
    """Write every authored text lane on its source dimension, read it back.

    The drawing only reads these lanes: set from the sheet they would write
    through to this part outside its recipe (#1942).
    """
    for feature, by_name in callouts.authored_text().items():
        displays = _named_dimensions(adapter, feature, set(by_name))
        for name, lanes in by_name.items():
            display, _dimension = displays[name]
            for lane, text in lanes.items():
                display.SetText(lane, text)
                printed = str(display.GetText(lane) or "")
                if callouts.callout_rows(printed) != callouts.callout_rows(text):
                    raise RuntimeError(
                        f"{name}@{feature}: text lane {lane} did not persist: "
                        f"{printed!r}"
                    )


def _dome(
    adapter,
    *,
    prefix: str,
    u_base: float,
    u_apex: float,
    sphere_r: float,
    sag: float,
    rim_r: float,
    rim_drive: str,
    station_drive: str,
    station_anchor: StationAnchor,
) -> SketchDims:
    """A spherical end on the Right plane (the MHA-DT-17 cap idiom): base on
    the end face at ``u_base``, apex on the axis at ``u_apex``, closed down
    the axis.  The arc runs CCW over its minor lobe, so it starts at the rim
    for a +Z end (apex at smaller u) and at the apex for a -Z end.  Its
    radius prints as ``<prefix>DomeR``.  ``<prefix>DomeZ`` stations the
    ``station_anchor`` point from the head seat."""
    toward_minus_z = u_apex > u_base
    u_centre = u_apex - sphere_r if toward_minus_z else u_apex + sphere_r
    dims = SketchDims()
    check(f"create_sketch {prefix} dome", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    check(
        f"{prefix} dome centerline",
        adapter.add_centerline(u_base, 0.0, u_apex, 0.0),
    )
    base = check(
        f"{prefix} dome base", adapter.add_line(u_base, 0.0, u_base, rim_r)
    )
    if toward_minus_z:
        arc_points = (u_apex, 0.0, u_base, rim_r)
    else:
        arc_points = (u_base, rim_r, u_apex, 0.0)
    arc = check(f"{prefix} dome arc", adapter.add_arc(u_centre, 0.0, *arc_points))
    close = check(
        f"{prefix} dome close", adapter.add_line(u_apex, 0.0, u_base, 0.0)
    )
    set_sketch_direct_db(adapter, False)
    check(
        f"{prefix} dome base vertical",
        adapter.add_sketch_constraint(base, None, "vertical"),
    )
    check(
        f"{prefix} dome close horizontal",
        adapter.add_sketch_constraint(close, None, "horizontal"),
    )
    check(
        f"{prefix} dome rim reach",
        adapter.add_sketch_dimension(
            f"{base}.end", "origin", "vertical_distance", rim_r
        ),
    )
    dims.record(f"{prefix}DomeRim", rim_drive)
    check(
        f"{prefix} dome sagitta",
        adapter.add_sketch_dimension(
            f"{close}.start", f"{close}.end", "horizontal_distance", sag
        ),
    )
    dims.record(f"{prefix}DomeSagDim", f'"{prefix}DomeSag"')
    check(
        f"{prefix} dome on axis",
        adapter.add_sketch_constraint(
            f"{base}.start", "origin", "horizontal_points"
        ),
    )
    station_point, station_u = {
        StationAnchor.BASE: (f"{base}.start", u_base),
        StationAnchor.APEX: (f"{close}.start", u_apex),
    }[station_anchor]
    check(
        f"{prefix} dome station",
        adapter.add_sketch_dimension(
            station_point, "origin", "horizontal_distance", abs(station_u)
        ),
    )
    dims.record(f"{prefix}DomeZ", station_drive)
    check(
        f"{prefix} dome radius",
        adapter.add_sketch_dimension(arc, None, "radial", sphere_r),
    )
    sag_name = f'"{prefix}DomeSag"'
    dims.record(
        f"{prefix}DomeR",
        f"(({rim_drive}) * ({rim_drive}) + {sag_name} * {sag_name}) / (2 * {sag_name})",
    )
    return dims


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import AddThreadParameters, RevolveParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)
    # The mm suffix is load-bearing: the equation manager reads bare numbers in
    # document units (see build_dt_crankshaft).
    for name, value in (
        ("HeadDia", HEAD_DIA),
        ("HeadLand", HEAD_LAND),
        ("ShankDia", DIA),
        ("TailDia", TAIL_DIA),
        ("TailShoulderStation", TAIL_SHOULDER_STATION),
        ("TipStation", TIP_STATION),
        ("HeadDomeSag", HEAD_DOME_SAG),
        ("TipDomeSag", TIP_DOME_SAG),
        ("SeatRadius", SEAT_FILLET_R),
    ):
        set_global(adapter, name, f"{value}mm")

    drive_jobs: list[tuple[str, str]] = []

    # --- Stepped profile ------------------------------------------------------
    # Right sketch (u, v) maps to model (-Z, Y): negative u runs from the
    # seat (origin) toward the front end; the head land lies at u > 0.  Every
    # axial station dimensions from the seat face: the tail's shoulder, and
    # the tail's end face, driven from the tip apex's station less the dome.
    u_rear = HEAD_LAND
    u_front = -TIP_ROOT_STATION
    profile = SketchDims()
    check("create_sketch pin profile", adapter.create_sketch("Right"))
    set_sketch_direct_db(adapter, True)
    axis = check(
        "pin axis centerline", adapter.add_centerline(u_rear, 0.0, u_front, 0.0)
    )
    points = [
        (u_rear, 0.0),
        (u_rear, R_HEAD),
        (0.0, R_HEAD),
        (0.0, R_SHANK),
        (-TAIL_SHOULDER_STATION, R_SHANK),
        (-TAIL_SHOULDER_STATION, R_TAIL),
        (u_front, R_TAIL),
        (u_front, 0.0),
    ]
    lines = add_line_chain(adapter, points)
    set_sketch_direct_db(adapter, False)
    for index, line in enumerate(lines):
        (_, v0), (_, v1) = points[index], points[(index + 1) % len(lines)]
        relation = "horizontal" if v0 == v1 else "vertical"
        check(
            f"pin profile {relation} {line}",
            adapter.add_sketch_constraint(line, None, relation),
        )
    (
        _head_back,
        head_rim,
        seat_face,
        shank,
        _shoulder_face,
        tail,
        _front_end,
        axis_edge,
    ) = lines
    check(
        "pin axis on the origin",
        adapter.add_sketch_constraint(
            f"{axis_edge}.end", "origin", "horizontal_points"
        ),
    )
    check(
        "seat on the origin",
        adapter.add_sketch_constraint(
            f"{seat_face}.start", "origin", "vertical_points"
        ),
    )
    for name, start, end, value, drive in (
        ("HeadLand", f"{head_rim}.start", f"{head_rim}.end", HEAD_LAND, '"HeadLand"'),
        (
            "TailShoulderStation",
            f"{seat_face}.end",
            f"{shank}.end",
            TAIL_SHOULDER_STATION,
            '"TailShoulderStation"',
        ),
        (
            "TailLength",
            f"{tail}.start",
            f"{tail}.end",
            TIP_ROOT_STATION - TAIL_SHOULDER_STATION,
            '"TipStation" - "TipDomeSag" - "TailShoulderStation"',
        ),
    ):
        dimension_between(
            adapter, start, end, "horizontal_distance", value, f"pin {name}"
        )
        profile.record(name, drive)
    for name, line, u_mid, radius in (
        ("HeadDia", head_rim, u_rear / 2.0, R_HEAD),
        ("ShankDia", shank, -TAIL_SHOULDER_STATION / 2.0, R_SHANK),
        (
            "TailDia",
            tail,
            -(TAIL_SHOULDER_STATION + TIP_ROOT_STATION) / 2.0,
            R_TAIL,
        ),
    ):
        add_diametric_linear_dimension(
            adapter, axis, line, (u_mid, radius + 4.0), name
        )
        profile.record(name, f'"{name}"')
    ensure_fully_defined(adapter, "pin profile sketch")
    check("exit_sketch pin profile", adapter.exit_sketch())
    name_last_feature(adapter, "PinProfile")
    drive_jobs += profile.apply(adapter, "PinProfile")
    check("revolve pin", adapter.create_revolve(RevolveParameters(angle=360.0)))
    name_last_feature(adapter, "Pin")
    volume = volume_check(
        adapter, "stepped pin with its tail", V_PROFILE, 0.005 * V_PROFILE
    )

    # --- Seat root: the tool-nose radius the print allows (R MAX) ---------------
    # Picked on the circular edge where the shank meets the seat face at
    # z = 0: the only edge through that point.
    check(
        "fillet seat root",
        adapter.add_fillet(SEAT_FILLET_R, [[R_SHANK, 0.0, 0.0]]),
    )
    name_last_feature(adapter, "SeatFillet")
    fillet_dim = name_dimensions(adapter, "SeatFillet", ["SeatRadius"])
    drive_jobs.append((fillet_dim[0], '"SeatRadius"'))
    volume = volume_check(
        adapter, "seat root fillet", volume + V_SEAT_FILLET, 0.005 * V_PROFILE
    )

    # --- Spherical ends ----------------------------------------------------------
    for (
        prefix,
        u_base,
        u_apex,
        sphere_r,
        sag,
        rim_r,
        rim_drive,
        station_drive,
        station_anchor,
        v_dome,
    ) in (
        (
            "Head",
            u_rear,
            u_rear + HEAD_DOME_SAG,
            HEAD_DOME_R,
            HEAD_DOME_SAG,
            R_HEAD,
            '"HeadDia" / 2',
            '"HeadLand"',
            StationAnchor.BASE,
            V_HEAD_DOME,
        ),
        (
            "Tip",
            u_front,
            u_front - TIP_DOME_SAG,
            TIP_DOME_R,
            TIP_DOME_SAG,
            R_TAIL,
            '"TailDia" / 2',
            '"TipStation"',
            StationAnchor.APEX,
            V_TIP_DOME,
        ),
    ):
        dims = _dome(
            adapter,
            prefix=prefix,
            u_base=u_base,
            u_apex=u_apex,
            sphere_r=sphere_r,
            sag=sag,
            rim_r=rim_r,
            rim_drive=rim_drive,
            station_drive=station_drive,
            station_anchor=station_anchor,
        )
        feature = f"{prefix}DomeProfile"
        ensure_fully_defined(adapter, f"{prefix.lower()} dome sketch")
        check(f"exit_sketch {prefix} dome", adapter.exit_sketch())
        name_last_feature(adapter, feature)
        drive_jobs += dims.apply(adapter, feature)
        check(
            f"revolve {prefix} dome",
            adapter.create_revolve(RevolveParameters(angle=360.0)),
        )
        name_last_feature(adapter, f"{prefix}Dome")
        volume = volume_check(
            adapter, f"{prefix.lower()} dome", volume + v_dome, 0.03 * v_dome
        )

    name_bore_axis(adapter, "Right Plane", 0.0, "Top Plane", 0.0, "pin axis")

    # Deferred drive equations, then re-check neutrality.
    force_rebuild(adapter)
    for dimension, expression in drive_jobs:
        drive_dimension(adapter, dimension, expression)
    force_rebuild(adapter)
    volume_check(
        adapter, "driven pin (equations neutral)", V_TOTAL, 0.005 * V_TOTAL
    )
    # The envelope: apex to tip along the axis, the head across it.
    bbox_extent_check(adapter, "pin apex to tip", "z", OVERALL_LENGTH, 0.01)
    bbox_extent_check(adapter, "head Ø (x)", "x", HEAD_DIA, 0.01)
    bbox_extent_check(adapter, "head Ø (y)", "y", HEAD_DIA, 0.01)

    # The #4-40 cosmetic thread, die-cut (owner ruling 2026-11-30, #3902,
    # design F): from the tail's edge at the tip dome back to where the
    # die's runout ends, TAIL_THREAD_RUNOUT ahead of the shoulder, so the
    # shaded views show the full thread the callout names.  It cuts nothing.
    check(
        f"cosmetic thread {TAIL_THREAD}",
        adapter.add_thread(
            AddThreadParameters(
                edge_point=[R_TAIL, 0.0, TIP_ROOT_STATION],
                standard="ansi_inch",
                size=TAIL_THREAD,
                end_type="blind",
                depth=TIP_ROOT_STATION - TAIL_SHOULDER_STATION - TAIL_THREAD_RUNOUT,
            )
        ),
    )
    volume_check(adapter, "cosmetic thread cuts nothing", V_TOTAL, 0.005 * V_TOTAL)

    # No other model-owned bands (drawing-simplicity-policy.md `How the
    # repository implements the guidelines`): the shank's Ø and the tail's are
    # references (the shank made to fit its mates, note 1; the tail the
    # thread's blank), and every station prints its places under the title
    # block. The tip dome's R prints the Haas leaves' 1/16 and 3/32 about its
    # 5/64 model (pd_transgear_pin_spec.TIP_DOME_R_LIMITS; R52 option B after
    # the owner's 2026-12-20 ask to fit the Haas gauge, #4171/#2144).
    set_limits(
        adapter,
        "TipDomeProfile",
        "TipDomeR",
        limits=TIP_DOME_R_LIMITS,
        places=DRAWING_PRECISION["TipDomeProfile"]["TipDomeR"],
        display_unit=UNIT,
    )

    apply_material(adapter, MATERIAL)
    apply_color(adapter, POLISHED_STEEL)
    report_mass_properties(adapter)
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, DRAWING_PRECISION)
    author_dimension_callouts(adapter)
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

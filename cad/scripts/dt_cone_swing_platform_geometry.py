r"""Plan geometry of the MHA-DT-20 cone swing platform.

SolidWorks-free: plate outline, lock-notch seat and chord, and base-fixed
swing hardware stations. The harmonic base reads these placements without
importing post, shaft, or tip-block specs. It still depends on the post body
envelope (`BLOCK_DIA` sets `PLATE_SOUTH_Z` and `PLATE_LEN`, which set the
notch exit and tapered edge used by ``swing_hardware_geometry`` for the base's
swing-stop hole). Spec-dependent mounting, web, and manufactured-stop checks
live in ``dt_cone_swing_platform_checks``; the fixed crank reference lives in
``dt_cone_swing_platform_crank_axis``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from _cone_axis_constants import PLATFORM_THICKNESS_MM
from dt_cone_post_envelope import BLOCK_DIA
from cone_line import (
    COS_I as _COS_I,
    INCLINE_DEG,
    PIVOT_STATION,
    POST_STATION,
    SIN_I as _SIN_I,
)

PLATE_T = PLATFORM_THICKNESS_MM  # 1/4" plate
# The outline prints .XX inch (#290, Main ruling: option (a)), so every
# printed outline station sits on the .01 in grid.
_GRID_XX = 0.254
HALF_WIDTH_N = 16.002  # .63 north (pivot/tip) half-width, east side (keeps
# full lock-slot seat)
WEST_HALF_N = 7.874  # .31 north half-width, west side (clears recentered
# north arbor pedestal while matching ch12 img09)
EAST_HALF_S = 23.876  # .94, widened for the v2 post's casting foot
WEST_HALF_S = 37.084  # 1.46 west half-width at the south end: the flare that
# makes the pivot -> lock-knob line solid plate (covers the notch seat + knob
# head)
NORTH_OVERHANG = 7.112  # .28 pivot -> north edge (plate continues past the pivot)


# The engaged plate follows the configured cone journal line.

# --- cone-pivot-post-v2 attachment footprint -------------------------------
# The casting and swing-pivot stations come from the live cone line.
POST_MAIN_DIA = BLOCK_DIA
POST_LOCAL_Z = POST_STATION - PIVOT_STATION
POST_SOUTH_MARGIN = 3.175  # 1/8 in least clearance beyond the post's south rim
# Round up to the grid so the south margin stays at least 1/8 in.
PLATE_LEN = round(
    math.ceil(
        round((NORTH_OVERHANG - POST_LOCAL_Z + POST_MAIN_DIA / 2.0 + POST_SOUTH_MARGIN)
              / _GRID_XX, 9)
    )
    * _GRID_XX,
    4,
)
PLATE_SOUTH_Z = NORTH_OVERHANG - PLATE_LEN
# The plan's four sharp corners.  Three carry rounded native corners (.XX
# radii), shared with the manufactured stop-fence enclosure; the southwest
# radius clears the relocated lock notch.  Radius 0.0 marks the south-east
# corner, which is not rounded: SE_CHAMFER below cuts it.
PLATE_CORNERS = (
    ("NE", -HALF_WIDTH_N, NORTH_OVERHANG, 9.906),  # .39
    ("NW", WEST_HALF_N, NORTH_OVERHANG, 7.874),  # .31
    ("SW", WEST_HALF_S, NORTH_OVERHANG - PLATE_LEN, 5.08),  # .20
    ("SE", -EAST_HALF_S, NORTH_OVERHANG - PLATE_LEN, 0.0),
)
ROUNDED_CORNERS = tuple(corner for corner in PLATE_CORNERS if corner[3] > 0.0)
# South-east corner chamfer (#1038; delegated ruling 2026-11-11, no precedent,
# owner review #2144). With the bank centered the post sits 5.07 nearer the
# front and the swung plate's south end passes frame column socket 0: pivot to
# socket center is 247.305, limiting outline reach past the column to
# 247.305 - 12.751 (socket radius) - 2.0 (running clearance) = 232.55, while
# the post foot rim reaches 231.85. At max certified swing the column is 2 deg
# off the plate axis so the south edge passes it; a larger corner radius would
# undercut the post foot. Defined by run along the south edge and rise up the
# east edge. build_dt_drive_train_assembly sweeps this outline against the
# socket (plate only; crank column excluded, #2616) and
# dt_cone_swing_platform_checks keeps the post foot contained on the plate.
SE_CHAMFER_RUN = 26.416  # 1.04
SE_CHAMFER_RISE = 8.636  # .34
_EAST_EDGE_DX_PER_DZ = (EAST_HALF_S - HALF_WIDTH_N) / PLATE_LEN
SE_CHAMFER_SOUTH_XZ = (-EAST_HALF_S + SE_CHAMFER_RUN, PLATE_SOUTH_Z)
SE_CHAMFER_EAST_XZ = (
    -EAST_HALF_S + SE_CHAMFER_RISE * _EAST_EDGE_DX_PER_DZ,
    PLATE_SOUTH_Z + SE_CHAMFER_RISE,
)
# The plan outline's sharp vertices, clockwise in (x, z) like PLATE_CORNERS:
# the corner rounds lie inside this polygon, so it bounds the plate.
PLATE_OUTLINE = (
    *((label, x, z) for label, x, z, _radius in PLATE_CORNERS[:3]),
    ("SE south", *SE_CHAMFER_SOUTH_XZ),
    ("SE east", *SE_CHAMFER_EAST_XZ),
)

# Open-ended lock notch runs from the engaged stud seat out through the plate's
# west edge. The cone-lock-knob stud is fixed to the base; swinging to
# disengage clears the stud and head so tightening onto bare base fences the
# mouth. Engaged pose is set at assembly (swing in to feeler/backlash on the
# tightest cone, then friction-clamp anywhere along the notch). The notch
# follows the swing arc's chord: at R ~ 192 over ~3 deg, the ~0.07 sagitta is
# absorbed by Ø6.35 stud clearance in SLOT_W.
#
# Local frame: the assembly places the plate at Ry(+INCLINE)
# (train._plate_local_to_machine), mapping local +x to machine west when
# engaged. West-side features (flare, lock notch) sit at +x; east-side at -x.
SLOT_W = 7.874  # .31: Ø6.35 stud clearance plus chord-vs-arc slack
# The notch seat was placed for the former stock O25.4-head knob (91882A425):
# the northern solution beside the post cleared the post but overlapped the
# T120/64T gear row, so the stud moved west to x 1.30 in on the southern solution
# where that head kept a 2 mm post gap.  The O15.875 93585A190 head keeps the
# same seat (plate and base unchanged) with a wider post gap; the drive train
# re-checks the head against the post, gears and stop at import.
SLOT_E_X = 33.02  # 1.30
LOCK_HEAD_POST_CLEARANCE = 2.0
# Floored to the grid: the seat moves south, away from the post.
SLOT_E_Z = round(
    math.floor(
        round(
            (
                POST_LOCAL_Z
                - math.sqrt(
                    (POST_MAIN_DIA / 2.0 + 25.4 / 2.0 + LOCK_HEAD_POST_CLEARANCE) ** 2
                    - SLOT_E_X**2
                )
            )
            / _GRID_XX,
            9,
        )
    )
    * _GRID_XX,
    4,
)
SLOT_R = math.hypot(SLOT_E_X, SLOT_E_Z)
# As the plate swings to disengage (big end away from the drum), the fixed stud
# sweeps the inverse rotation in plate coordinates: unit tangent (-z, x)/R at E,
# outward toward the west edge (+x) and slightly north (+z).
SLOT_TX, SLOT_TZ = -SLOT_E_Z / SLOT_R, SLOT_E_X / SLOT_R


def _west_edge_x(z_local: float) -> float:
    """Authored x of the west taper edge at local z (linear WEST_HALF_N -> WEST_HALF_S)."""
    return (
        WEST_HALF_N
        + (WEST_HALF_S - WEST_HALF_N) * (NORTH_OVERHANG - z_local) / PLATE_LEN
    )


def _chord_exit_travel(x0: float, z0: float) -> float:
    """Stud travel from (x0, z0) along the chord to the west taper edge."""
    # solve x0 + t*TX = _west_edge_x(z0 + t*TZ) for t (both sides linear)
    k = (WEST_HALF_S - WEST_HALF_N) / PLATE_LEN
    return (WEST_HALF_N + k * (NORTH_OVERHANG - z0) - x0) / (SLOT_TX + k * SLOT_TZ)


# Stud travel from the engaged seat to the mouth. Past this the stud is out of
# the plate; the shared hardware calculation adds the knob head radius to
# derive the disengaged pose.
NOTCH_EXIT_TRAVEL = _chord_exit_travel(SLOT_E_X, SLOT_E_Z)
_MOUTH_OVERSHOOT = 4.0  # cut ends past the edge so the mouth opens clean
SLOT_OUT_X = SLOT_E_X + (NOTCH_EXIT_TRAVEL + _MOUTH_OVERSHOOT) * SLOT_TX
SLOT_OUT_Z = SLOT_E_Z + (NOTCH_EXIT_TRAVEL + _MOUTH_OVERSHOOT) * SLOT_TZ
# Plan angle of the notch chord from the plate's east-west line (climbs north
# toward the west edge). Printed as a driven reference; sketch geometry pins
# the chord itself.
NOTCH_RUN_DEG = math.degrees(math.atan2(SLOT_TZ, SLOT_TX))

STOP_LOCAL_Z = -105.0


@dataclass(frozen=True, slots=True)
class SwingHardwareGeometry:
    """Shared machine-frame stations for the base-fixed lock and travel stop."""

    lock_xz: tuple[float, float]
    disengage_deg: float
    stop_contact_xz: tuple[float, float]
    stop_xz: tuple[float, float]
    stop_engaged_gap: float


# Designed clear air between the lock-knob head and the notch mouth at the
# disengaged stop, so the knob can be tightened onto bare base to fence the
# mouth.  Sized when the plate outline printed .X (+/-0.8 mm) and the base
# stop/stud holes .XX (+/-0.51/axis): the linear worst case then spent 4.41
# and kept >= 2.0 mm (U27).  The outline now prints .XX inch (+/-.01), so the
# same margin holds with more to spare.  The base derives its swing-stop hole
# from this function.
DISENGAGE_HEAD_MARGIN = 6.5


def swing_hardware_geometry(
    pivot_xz: tuple[float, float],
    *,
    lock_head_dia: float,
    stop_contact_dia: float,
) -> SwingHardwareGeometry:
    """Derive the lock seat and stop contact once from the platform outline.

    ``stop_contact_dia`` is the stop diameter the plate edge bears on (the
    seated screw's head)."""
    if lock_head_dia <= 0.0 or stop_contact_dia <= 0.0:
        raise ValueError("swing hardware diameters must be positive")

    def placed(x_local: float, z_local: float, angle_rad: float) -> tuple[float, float]:
        c, s = math.cos(angle_rad), math.sin(angle_rad)
        return (
            pivot_xz[0] + x_local * c + z_local * s,
            pivot_xz[1] - x_local * s + z_local * c,
        )

    incline_rad = math.radians(INCLINE_DEG)
    lock_xz = placed(SLOT_E_X, SLOT_E_Z, incline_rad)
    disengage_deg = math.degrees(
        (NOTCH_EXIT_TRAVEL + lock_head_dia / 2.0 + DISENGAGE_HEAD_MARGIN) / SLOT_R
    )
    disengaged_rad = incline_rad + math.radians(disengage_deg)

    east_slope = (EAST_HALF_S - HALF_WIDTH_N) / PLATE_LEN
    stop_local_x = -(HALF_WIDTH_N + east_slope * (NORTH_OVERHANG - STOP_LOCAL_Z))
    edge_out_local = (-1.0, east_slope)
    edge_norm = math.hypot(*edge_out_local)
    edge_out_local = (
        edge_out_local[0] / edge_norm,
        edge_out_local[1] / edge_norm,
    )

    contact_xz = placed(stop_local_x, STOP_LOCAL_Z, disengaged_rad)
    c_dis, s_dis = math.cos(disengaged_rad), math.sin(disengaged_rad)
    edge_out_disengaged = (
        edge_out_local[0] * c_dis + edge_out_local[1] * s_dis,
        -edge_out_local[0] * s_dis + edge_out_local[1] * c_dis,
    )
    stop_xz = (
        contact_xz[0] + edge_out_disengaged[0] * stop_contact_dia / 2.0,
        contact_xz[1] + edge_out_disengaged[1] * stop_contact_dia / 2.0,
    )

    engaged_edge_xz = placed(stop_local_x, STOP_LOCAL_Z, incline_rad)
    edge_out_engaged = (
        edge_out_local[0] * _COS_I + edge_out_local[1] * _SIN_I,
        -edge_out_local[0] * _SIN_I + edge_out_local[1] * _COS_I,
    )
    stop_delta = (
        stop_xz[0] - engaged_edge_xz[0],
        stop_xz[1] - engaged_edge_xz[1],
    )
    engaged_gap = (
        stop_delta[0] * edge_out_engaged[0]
        + stop_delta[1] * edge_out_engaged[1]
        - stop_contact_dia / 2.0
    )
    return SwingHardwareGeometry(
        lock_xz=lock_xz,
        disengage_deg=disengage_deg,
        stop_contact_xz=contact_xz,
        stop_xz=stop_xz,
        stop_engaged_gap=engaged_gap,
    )



"""Measured native spring placements for the supported assembly presets.

Analytic spring_mount_geom poses remain the force/catalog model. Assemblies use
these measured poses directly; unsupported stations never trigger fitting.
"""

from __future__ import annotations

import sm_gooseneck_geom
import sm_gooseneck_spring_joint as spring_joint
import sm_vn_gooseneck_shoulder_screw_spec as shoulder_screw
from _channel_spring_seats import (
    SettledSpring,
    _active_preset,
    _pose_number,
    _spring,
    channel_seat,
)

__all__ = [
    "SettledSpring",
    "channel_seat",
    "counter_seat",
    "counter_upper_support_geometry",
]


def counter_upper_support_geometry() -> dict[str, str | float]:
    """Identify the actual upper support measured by the native fixture.

    Older integral-shank, die-relief and clamped-eye certificates do not
    measure this support: owner ruling 2026-11-08 (Pedro), #2144 item 11.4
    (superseding #1951's clamped eye) seats the purchased MHA-SM-VN-56
    slotted shoulder screw (McMaster 91829A566) on the flush end face of the
    Ø12.70 tube arm, and the loop rides free on the Ø6.35 shoulder, resting
    on that end face.  Owner rulings 2026-11-08 (Pedro), #2315: the end face
    and the plain #10-24 tap (no counterbore) belong to MHA-SM-05, the end
    plug bonded into MHA-SM-01's arm end, so the plug terms below are that
    part's head and overall length.
    Owner ruling 2026-11-08 (Pedro), #2144 item 11.4: bare slotted McMaster
    91829A566, washer dropped; the head retains the loaded eye
    (``eye_retainer``), so a certificate gated on the former washer cannot
    stand.
    Channel measurements are unchanged; the analytic force and clearance model
    never depends on a native certificate.
    """
    return {
        "component": shoulder_screw.PART_NAME,
        # A literal, as the identity is (test-pinned to the registry row), so
        # the channel seats importing this module never re-key on that row.
        "number": "MHA-SM-VN-56",
        "supplier_sku": shoulder_screw.SKU,
        "thread": shoulder_screw.THREAD,
        "pitch_mm": shoulder_screw.PITCH,
        "major_dia_mm": shoulder_screw.MAJOR_DIA,
        "thread_length_mm": shoulder_screw.THREAD_LENGTH,
        "shoulder_dia_mm": shoulder_screw.SHOULDER_DIA,
        "shoulder_length_mm": shoulder_screw.SHOULDER_LENGTH,
        "head_dia_mm": shoulder_screw.HEAD_DIA,
        "head_height_mm": shoulder_screw.HEAD_HEIGHT,
        "drive_slot_width_mm": shoulder_screw.SLOT_WIDTH,
        "drive_slot_depth_mm": shoulder_screw.SLOT_DEPTH,
        "eye_retainer": "head",
        "eye_gap_mm": sm_gooseneck_geom.SPRING_EYE_GAP,
        "arm_end_x_mm": sm_gooseneck_geom.ARM_END_X,
        "spring_eye_x_mm": sm_gooseneck_geom.SPRING_EYE_X,
        "tube_dia_mm": sm_gooseneck_geom.TUBE_DIA,
        "plug_head_length_mm": sm_gooseneck_geom.PLUG_HEAD_LENGTH,
        "plug_length_mm": sm_gooseneck_geom.PLUG_LENGTH,
        "plug_edge_break_mm": spring_joint.CALIBRATED_EDGE_BREAK,
    }


def counter_seat() -> tuple[SettledSpring, float]:
    """Return the fixed counter placement and gooseneck height for this bank."""
    record = _active_preset()["counter"]
    if record.get("upper_support") != counter_upper_support_geometry():
        raise ValueError(
            "Stale counter native calibration: upper support must be the "
            "purchased MHA-SM-VN-56 shoulder screw (McMaster 91829A566, Ø6.35 "
            "shoulder, 10-24 thread) seated on the MHA-SM-05 end plug's face, "
            "the eye free on its shoulder (#2144 item 11.4, #2315). Rebuild "
            "sm-vn-gooseneck-shoulder-screw, sm-gooseneck-end-plug and "
            "sm-gooseneck, then run diagnostics/calibrate_spring_seats.py "
            "--presets neutral square --counter-only --write on a licensed "
            "farm/native seat; older support measurements cannot certify this "
            "joint."
        )
    return (
        _spring(record, expected_clocking="half_turn"),
        _pose_number(record["gooseneck_origin_y_mm"], "gooseneck_origin_y_mm"),
    )

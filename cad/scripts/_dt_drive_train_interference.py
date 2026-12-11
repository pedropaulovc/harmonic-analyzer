"""Explicit, volume-bounded interference-fit contract for the drive train.

Most nominal CAD solids must never overlap. A small set of manufactured
interference fits intentionally do; keeping those exceptions here lets both
the assembly build and the reopened soundness gate apply the same exact pair
and maximum-volume contract. Only build_dt_drive_train_assembly (and the
assemblies that contain it) and verify_soundness:dt_drive_train fold this
module, so it imports only what its own pairs need.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from _hole_spec import blind_cut_dia_mm
from _hole_spec import THREAD_MAJOR_MM
from _hole_spec import TAP_DRILL_MM
from _interference_common import numbered_pairs, smooth_annulus_limit_mm3
from dt_crank_hub_spec import (
    HUB_BARREL_DIA as _HUB_W,
    HUB_BORE_DIA as _HUB_BORE,
    SERVICE_PIN_HOLE_SPEC as _HUB_PILOT_SPEC,
)
from dt_crank_pin_spec import (
    BIG_END_DIA as _PIN_D0,
    PIN_LENGTH as _PIN_L,
    SMALL_END_DIA as _PIN_D1,
)
from dt_crank_pin_ring_spec import PIN_PROUD as _PIN_PROUD

# The shaft diameter's owner, not dt_crankshaft_spec: this table and the drive
# train's soundness gate need only the diameter, so a crankshaft length or
# station edit must not re-key them.
from dt_crank_hub_geometry import SHAFT_DIA as _CS_DIA

# Only nominal penetration is shared across assemblies, not the part's full
# drawing/placement recipe (which depends on the cone/channel station grid).
from dt_post_mount_stack import POST_SCREW_ENGAGEMENT_NOMINAL as _POST_SCREW_ENGAGEMENT
from sh_vn_arbor_set_screw_spec import LENGTH as _ARBOR_SET_SCREW_LENGTH
from sh_vn_arbor_set_screw_spec import THREAD as _ARBOR_SET_SCREW_THREAD
from _sprocket_seat_geometry import DRIVE_PIN_DIA as _SEAT_PIN_DIA
from _sprocket_seat_geometry import DRIVE_PIN_HOLE_DIA as _SEAT_PIN_HOLE_DIA
from sh_vn_sprocket_drive_pin_spec import PRESS_DEPTH as _CRANK_SEAT_PIN_DEPTH
from dt_vn_pinion_cam_set_screw_spec import LENGTH as _CAM_SET_SCREW_LENGTH
from dt_vn_pinion_cam_set_screw_spec import THREAD as _CAM_SET_SCREW_THREAD


# Crank taper pin in its PILOT holes (ch11 p.14; #1678): the hub pre-drills its
# #14 (4.623) pilot, then at assembly #14 is match-drilled through the hub
# pilot into the shaft and both are taper-reamed 1:48 together (so both model
# holes are #14).  Bound each overlap at 1.10 x the analytic
# frustum-minus-cylinder volume over the receiver span (hub barrel minus its
# through bore; shaft diameter).  The arm is outboard of this station and has
# no MHA-DT-09 overlap.

_HUB_PILOT = blind_cut_dia_mm(_HUB_PILOT_SPEC)
_CS_PILOT = _HUB_PILOT  # #14 drill (build_dt_crankshaft's wizard cross-hole)


def _pin_overlap(s0: float, s1: float, hole_dia: float) -> float:
    """Volume of the taper pin over axial stations s0..s1 outside a straight ``hole_dia`` bore."""
    n = 200
    total = 0.0
    for i in range(n):
        s = s0 + (s1 - s0) * (i + 0.5) / n
        d = _PIN_D0 - (_PIN_D0 - _PIN_D1) * s / _PIN_L
        total += max(0.0, math.pi / 4.0 * (d * d - hole_dia * hole_dia)) * (s1 - s0) / n
    return total


# Hub -X face at s=PIN_PROUD; its axial shaft bore occupies the middle chord.
_HUB_S0, _HUB_S1 = _PIN_PROUD, _PIN_PROUD + _HUB_W
_BORE_S0 = _PIN_PROUD + (_HUB_W - _HUB_BORE) / 2.0
_BORE_S1 = _BORE_S0 + _HUB_BORE
_CS_S0 = _PIN_PROUD + (_HUB_W - _CS_DIA) / 2.0
_CS_S1 = _CS_S0 + _CS_DIA
_CRANK_PIN_HUB_MM3 = _pin_overlap(_HUB_S0, _BORE_S0, _HUB_PILOT) + _pin_overlap(
    _BORE_S1, _HUB_S1, _HUB_PILOT
)
_CRANK_PIN_SHAFT_MM3 = _pin_overlap(_CS_S0, _CS_S1, _CS_PILOT)

# SolidWorks-kernel observations (+10% headroom) for stock screws in MHA-DT-21:
# - Pinch screw 91794A112 (17-wide block): 7.8008 mm3 (8b1bdef31, 20260925T225229777Z).
# - Hold-down MHA-DT-VN-60 (91251A108 #4-40 x 3/8 SHCS): 5.6585 mm3 (cc7f631ab, 20260929T224514758Z).
_TIP_PINCH_OBSERVED_MM3 = 7.8008
_TIP_PINCH_GATE_LIMIT_MM3 = _TIP_PINCH_OBSERVED_MM3 * 1.10
_TIP_HOLDDOWN_OBSERVED_MM3 = 5.6585
_TIP_HOLDDOWN_GATE_LIMIT_MM3 = _TIP_HOLDDOWN_OBSERVED_MM3 * 1.10
# MHA-DT-39 1/4-28 end screw (owner decision C1 keyed, 2026-11-09, PR #1992;
# .44 block owner ruling 2026-11-20, #2726): 34.9463 mm3 full tapped depth
# (5b360c8fee, #3183, 20261120T223603596Z; 34.1729 in the .43 block).
_END_SCREW_OBSERVED_MM3 = 34.9463
_END_SCREW_GATE_LIMIT_MM3 = _END_SCREW_OBSERVED_MM3 * 1.10

ALLOWED_PAIRS: Mapping[frozenset[str], float] = {
    frozenset(("dt-crank-pin-1", "dt-crank-hub-1")): 1.10 * _CRANK_PIN_HUB_MM3,
    frozenset(("dt-crank-pin-1", "dt-crankshaft-1")): 1.10 * _CRANK_PIN_SHAFT_MM3,
    # MHA-DT-VN-70 #2-56 major in the arm's #50 tap drill: the stock 6.35
    # shank minus the 1.194 jack-chain wire under its head and 0.02 face air.
    frozenset(
        ("dt-vn-keeper-chain-screw-1", "dt-crank-arm-1")
    ): smooth_annulus_limit_mm3(THREAD_MAJOR_MM["#2-56"], TAP_DRILL_MM["#2-56"], 5.14),
    # MHA-DT-32 #6-32 major in the arm's #36 tap drill: the full thread past the
    # 1.5 relief (6.5 of the 8.0 arm) plus its 0.5 lead cone.  The size is
    # named here, not imported from dt_crank_handle_pivot_screw_spec, so this
    # table stays clear of the handle specs; the MHA-DT-32 tests pin
    # it to that spec's THREAD_SIZE.
    frozenset(
        ("dt-crank-handle-pivot-screw-1", "dt-crank-arm-1")
    ): smooth_annulus_limit_mm3(THREAD_MAJOR_MM["#4-40"], TAP_DRILL_MM["#4-40"], 7.0),
    # MHA-DT-39's 1/4-28 thread in the tapped block, observed above.
    frozenset(
        ("dt-cone-tip-end-screw-1", "dt-cone-tip-block-1")
    ): _END_SCREW_GATE_LIMIT_MM3,
    frozenset(
        ("dt-vn-cone-tip-pinch-screw-1", "dt-cone-tip-block-1")
    ): _TIP_PINCH_GATE_LIMIT_MM3,
    frozenset(
        ("dt-vn-cone-tip-block-screw-1", "dt-cone-tip-block-1")
    ): _TIP_HOLDDOWN_GATE_LIMIT_MM3,
    # Loctite 638 slip fits (#2469, fit audit Q11) are line-to-line nominal.
    # U30 (I22): MHA-DT-VN-61 (1/4-20, major 6.35) in #7 (5.105) MHA-DT-20 tap;
    # smooth-annulus upper bound until first drive-train leaf observes overlap.
    **numbered_pairs(
        "dt-vn-post-mount-screw",
        (1, 2),
        "dt-cone-swing-platform",
        smooth_annulus_limit_mm3(6.35, 5.105, _POST_SCREW_ENGAGEMENT),
    ),
    # #743 Q3: MHA-DT-VN-64 #4-40 apex set screw in each pedestal crown tap
    # (south first, matching suffixes). #911: smooth-annulus upper bound until
    # pinned to measured overlap x 1.10 from the first drive-train leaf (#838).
    **numbered_pairs(
        "sh-vn-arbor-set-screw",
        range(1, 3),
        "dt-arbor-pedestal",
        smooth_annulus_limit_mm3(
            THREAD_MAJOR_MM[_ARBOR_SET_SCREW_THREAD],
            TAP_DRILL_MM[_ARBOR_SET_SCREW_THREAD],
            _ARBOR_SET_SCREW_LENGTH,
        ),
        second_number=None,
    ),
    # The two MHA-SH-VN-60 dowels pressed through MHA-DT-11's seat-collar reams
    # (ø2.38125 pin in a ø2.3622 (.0930) ream over the press depth): the press fit.
    **numbered_pairs(
        "sh-vn-sprocket-drive-pin",
        range(1, 3),
        "dt-crankshaft",
        smooth_annulus_limit_mm3(
            _SEAT_PIN_DIA, _SEAT_PIN_HOLE_DIA, _CRANK_SEAT_PIN_DEPTH
        ),
    ),
    # MHA-DT-VN-72's plain #2-56 major in each MHA-DT-23 cam's tap drill (front
    # cam first, matching suffixes): bounded over its whole length, more than
    # the tap holds; its point only touches the MHA-DT-17 flat.
    **numbered_pairs(
        "dt-vn-pinion-cam-set-screw",
        range(1, 3),
        "dt-pinion-cam",
        smooth_annulus_limit_mm3(
            THREAD_MAJOR_MM[_CAM_SET_SCREW_THREAD],
            TAP_DRILL_MM[_CAM_SET_SCREW_THREAD],
            _CAM_SET_SCREW_LENGTH,
        ),
        second_number=None,
    ),
}

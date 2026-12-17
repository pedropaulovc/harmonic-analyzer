"""The MHA-MS-00 stick and stop in their in-use pose, along the bank (#3112).

In use (#2434 option 2, MHA-MS-00 steps 11-13A) the stick lies graduations up
on one MHA-CH-06 rocker arm's top edge, crank home, its 10 end on that arm's
MHA-CH-01 bar; the stop hangs under it, thumbscrew down, its end face on the
arm's outer tip land. ``ms_stick_registration`` places all of that in the
rocker's plane. This module adds the third axis, along the bank (machine z),
and checks what stands beside the stick and the stop there:

* the neighbouring amplitude bars, between which the stick lies on every arm,
  and at the end arms (rockers 1 and 20) the pivot bracket's ear, which near
  the pivot stands above the top edge beside the stick;
* at rockers 1 and 20, the frame columns and what they carry.

Nothing else stands within the stop's reach: the v57 release's per-component
boxes hold no part but the rocker arms within 99 mm of the bank's middle in
machine z, from x 210 to 262 and y 100 to 300 (the stop sits outboard of the
tips, x 217 to 241, y 255 to 282).

Every check takes the bands at their worst (tolerance-policy.md, "Checks in
spec modules and tests"; check register test-ms-stick-in-use-clearance) and
must clear by the .001 in the shop reads a size to. SolidWorks-free.
"""

from __future__ import annotations

import math

import pytest

import _cone_axis_constants as axis
import _mcmaster_90114a124 as plate_screw
import ch_amplitude_bar_spec as bar
import ch_pivot_bracket_spec as bracket
import ch_rocker_arm_spec as arm
import fr_tube_frame_spec as tube
import fr_vn_tube_frame_cap_spec as cap
import frame_column_stations as stations
import ms_stick_registration as registration
import ms_stick_spec as stick
import ms_stop_spec as stop
import rocker_bank_layout as rocker
import sh_column_clamp_back_geom as clamp
import sh_column_clamp_fit as clamp_fit
import sh_vn_thumb_screw_spec as thumb
from _printed_tolerance import printed_band_mm
from test_channel_axial_budget import (
    _bar_end_offset_max,
    _carry,
    _slot_centre_band,
    _slot_spacing_min,
)

MARGIN_MIN = 0.0254  # .001 in, the place the shop reads a size to

# The stick's .315 at the shop's .XXX analysis band.
STICK_WIDTH_MAX = stick.BODY_WIDTH + stick.BODY_FIT_TOLERANCE_MM
STICK_WIDTH_MIN = stick.BODY_WIDTH - stick.BODY_FIT_TOLERANCE_MM
END_ARMS = (0, rocker.COUNT - 1)  # rockers 1 and 20


def _bar_face_reach(j: int) -> float:
    """How far bar j's face toward a neighbouring arm stands from its own
    arm's cam slot centre: its rod's printed locations and its notch's
    position at their worst, no float credited. The stick, laid between two
    bars, pushes each back through its float (the ring in its slot, the fork
    on its strap, the foot notch on the strap), which moves no bar's station.
    Up the bar to the stick's top face, the lean off the lever adds its
    share."""
    lean = _bar_end_offset_max(j) / bar.TOP_PIN_Y * (
        bar.BOTTOM_NOTCH_HEIGHT + stick.BODY_THICKNESS
    )
    strap = _carry() - arm.STRAP_HUB_SYMMETRY / 2.0  # the strap, not the hub
    return strap + bar.NOTCH_OFFSET_TOLERANCE_MM + bar.BAR_WIDTH / 2.0 + lean


def _interior_lane(j: int) -> float:
    """The least room between the bars on arms j - 1 and j + 1, where the
    stick lies on arm j: their cam slots two stations apart at their
    closest."""
    return _slot_spacing_min(2) - _bar_face_reach(j - 1) - _bar_face_reach(j + 1)


def _ear_lane(j: int) -> float:
    """At end arm j, near the pivot, the least room between its ear's inner
    face (at its locate band) and the bar on the next arm in."""
    if j == 0:
        ear = rocker.SOUTH_EAR_STANDOFF - rocker.EAR_LOCATE_BAND[0]
        inner = 1
        slot = -_slot_centre_band(inner)[0]
    else:
        ear = rocker.NORTH_EAR_STANDOFF - rocker.EAR_LOCATE_BAND[1]
        inner = j - 1
        slot = _slot_centre_band(inner)[1]
    return ear + rocker.PITCH - slot - _bar_face_reach(inner)


def _stop_reach() -> float:
    """The farthest the stop reaches along the bank from the stick's centre
    plane, either side. The stick may lie anywhere across the rebate (its
    sliding clearance, the rebate at +.010), so on the back-wall side the
    reach is the rebate and the wall less half the narrowest stick, and the
    thumbscrew's head (under the floor in use); on the cover side, the stick
    against the back wall, the rebate less half the stick, the cover plate
    and its screw heads."""
    window = stop.WINDOW_WIDTH + stop.WINDOW_SIZE_TOLERANCE_MM[1]
    wall = stop.BACK_WALL_THICKNESS + printed_band_mm(2, unit=stop.UNIT)
    plate = stop.PLATE_THICKNESS + stop.PLATE_THICKNESS_TOLERANCE_MM
    head = thumb.HEAD_DIA / 2.0 + printed_band_mm(2, unit=stop.UNIT)  # its .17 station
    back = max(window + wall, stop.THUMB_AXIS_Z + head) - STICK_WIDTH_MIN / 2.0
    cover = (window - STICK_WIDTH_MIN / 2.0) + max(
        plate + plate_screw.HEAD_H, head - stop.THUMB_AXIS_Z
    )
    return max(back, cover)


def _stop_outer_z(j: int) -> float:
    """The stop's farthest |z| on end arm j. The arm stands off its station by
    up to END_ARM_FOLLOW_MAX; at the tip nothing holds the stick across the
    arm but the arm itself, so its centre can stand as far out as rests its
    near edge on the arm's far face."""
    on_arm = (STICK_WIDTH_MAX + arm.ARM_THICKNESS + arm.ARM_THICKNESS_BAND[0]) / 2.0
    return abs(rocker.hub_mid_z(j)) + rocker.END_ARM_FOLLOW_MAX + on_arm + _stop_reach()


def _column_inner_z() -> float:
    """The least |z| anything on a frame column reaches toward the bank, at
    any height: the tube, its cap's flare, or a column clamp's back half (the
    MHA-PD-07 support bar's and the magnifier wheel bar's clamps face the
    bank) at its printed depth, grip offset and bore clearance. The tube may
    stand anywhere in its matched socket, and the socket station takes the
    base's title block."""
    clamp_back = (
        clamp.DEPTH
        + clamp_fit.GRIP_OFFSET_BAND
        + printed_band_mm(clamp_fit.BACK_DEPTH_PLACES, unit=clamp_fit.UNIT)
        + clamp_fit.BORE_DIAMETRAL_CLEARANCE[1] / 2.0
    )
    reach = max(tube.OUTER_DIA / 2.0, cap.MAX_OUTER_DIAMETER / 2.0, clamp_back)
    socket = (stations.COLUMN_SOCKET_MATCH_BORE_MAX - tube.OUTER_DIA) / 2.0
    station = printed_band_mm(3, unit="in")
    return (
        min(abs(axis.FRAME_FRONT_COLUMN_Z), abs(axis.FRAME_REAR_COLUMN_Z))
        - station
        - socket
        - reach
    )


@pytest.mark.parametrize("j", range(1, rocker.COUNT - 1))
def test_the_stick_lies_flat_between_the_neighbouring_bars(j: int) -> None:
    """The pack's 0.44 per side (#2434, 2026-11-14) is nominal. At the worst
    the neighbours stand off their slots by their rods' printed locations,
    and the stick fits once it has pushed them back through their float."""
    assert _interior_lane(j) - STICK_WIDTH_MAX >= MARGIN_MIN


@pytest.mark.parametrize("j", END_ARMS)
def test_at_rockers_1_and_20_the_stick_lies_between_the_ear_and_the_next_bar(
    j: int,
) -> None:
    """With the bar at zero the stick's 10 end lies over the pivot, where the
    end arm's ear rises above the top edge beside it (precondition: it does,
    at the stick's lower 10-end corner); the stick must drop between the ear
    and the next arm's bar."""
    corner_x, corner_y = registration.register(0.0).ten_end_bottom
    off = corner_x - registration.PIVOT[0]
    assert abs(off) < bracket.EAR_ARCH_R
    ear_top = (
        registration.PIVOT[1]
        + bracket.ARCH_LIFT
        - bracket.HEIGHT_BAND
        + math.sqrt(bracket.EAR_ARCH_R**2 - off**2)
    )
    assert ear_top > corner_y
    assert _ear_lane(j) - STICK_WIDTH_MAX >= MARGIN_MIN


@pytest.mark.parametrize("j", END_ARMS)
def test_at_rockers_1_and_20_the_stop_clears_the_frame_columns(j: int) -> None:
    """A plane square to the bank parts the stop and stick from every column
    and what it carries, whatever their heights and x: the issue's case,
    thumbscrew down under the tips beside the columns."""
    assert _column_inner_z() - _stop_outer_z(j) >= MARGIN_MIN

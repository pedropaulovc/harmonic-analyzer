"""Worst-case contracts of the transgear knob stack (R9-52, R9-53, R9-54).

The MHA-PD-08 knob shaft's 1/4-20 stud and knurl, the MHA-PD-22 drive
collar's reamed bore pressed on that knurl (owner ruling 2026-11-29, #3902)
and its rear-face clamp reaction on actual gear face F, and the MHA-PD-13
thumbnut, each pair judged at the printed worst case (drawing-guidelines.md
rule 17 (walls and webs)). Every corner is recomputed from printed values and
places, not read back from derived constants; reloads prove the refusal
guards.
"""

from __future__ import annotations

import importlib.util
import math

import pytest

import pd_transgear_drive_collar_spec as collar
import pd_transgear_knob_shaft_spec as shaft
import _sprocket_seat_geometry as removable
import pd_transgear_thumbnut_spec as nut
from _printed_tolerance import angular_band_deg, printed_band_mm

INCH = 25.4
PITCH = INCH / 20.0
# ASME B1.1 1/4-20 UNC limits as tabled by Engineers Edge and ITP Bolt:
# https://www.engineersedge.com/screw_threads_chart.htm
# https://itpbolt.com/wp-content/uploads/2015/08/Class-2B-Internal-Threads.pdf
MAJOR_2A = (0.2408 * INCH, 0.2489 * INCH)
PD_2A_MIN = 0.2127 * INCH
MINOR_2B_MIN = 0.196 * INCH
# The shared tap/native-thread registry carries the basic major in mm.
BASIC_MAJOR = 6.35
# Conservative thread-root estimate: a basic half-depth under the smallest
# 2A pitch diameter (the dt_crank_handle_pivot_screw_spec construction).
ROOT_2A_MIN = PD_2A_MIN - 0.649519 * PITCH
ENGAGEMENT_FLOOR = 1.5 * BASIC_MAJOR


def _limits(value: float, places: int, unit: str = shaft.UNIT) -> tuple[float, float]:
    band = printed_band_mm(places, unit=unit)
    return value - band, value + band


def _stud_places(name: str) -> int:
    return shaft.DRAWING_PRECISION["StudProfile"][name]


def _reloaded_collar(monkeypatch, module, name: str, value):
    """A fresh execution of the collar spec with one upstream value patched."""
    monkeypatch.setattr(module, name, value)
    fresh_spec = importlib.util.spec_from_file_location(
        "_drive_collar_perturbed", collar.__file__
    )
    fresh = importlib.util.module_from_spec(fresh_spec)
    fresh_spec.loader.exec_module(fresh)
    return fresh


def _reloaded_nut(monkeypatch, angular_row: float):
    # Perturb the nut's angular row only.
    with pytest.MonkeyPatch.context() as local:
        local.setattr(
            "_printed_tolerance.angular_band_deg", lambda: angular_row
        )
        fresh_spec = importlib.util.spec_from_file_location(
            "_thumbnut_perturbed", nut.__file__
        )
        fresh = importlib.util.module_from_spec(fresh_spec)
        fresh_spec.loader.exec_module(fresh)
    return fresh


def test_the_knurl_presses_into_the_reamed_bore_and_the_stud_passes_it(
    monkeypatch,
) -> None:
    """The collar is reamed .2510 and the knurl's crests are turned to the
    measured bore plus .0010-.0020 (#3902): the knurl's analysis band is the
    bore's plus the press, and the largest 2A stud passes the smallest bore."""
    bore = tuple(collar.BORE_DIA + delta for delta in sorted(collar.BORE_DIA_BAND))
    knurl = tuple(shaft.KNURL_DIA + delta for delta in sorted(shaft.KNURL_DIA_BAND))
    press = shaft.KNURL_INTERFERENCE
    assert bore == pytest.approx((0.2510 * INCH, 0.2515 * INCH))
    assert press == pytest.approx((0.0010 * INCH, 0.0020 * INCH))
    # The largest knurl in the largest bore carries the press's largest end.
    assert knurl[1] == pytest.approx(bore[1] + press[1])
    assert knurl[0] == pytest.approx(bore[0] + press[0])
    stud_air = bore[0] / 2.0 - max(shaft.THREAD_BLANK_LIMITS) / 2.0
    assert stud_air == pytest.approx(0.00105 * INCH)
    assert stud_air > 0.0
    # The rear mouth seats on F clear of the neck's root corner, the knurl's
    # runout spent with no common-axis credit.
    corner = (
        _limits(shaft.FRONT_RELIEF_DIA, shaft.FRONT_RELIEF_DIA_PLACES)[1] / 2.0
        + shaft.FRONT_CORNER_RADIUS_MAX
        + shaft.KNURL_TOTAL_RUNOUT / 2.0
    )
    assert collar.ROOT_CORNER_BORE_AIR_MIN == pytest.approx(bore[0] / 2.0 - corner)
    assert collar.ROOT_CORNER_BORE_AIR_MIN > 0.0
    with pytest.raises(AssertionError, match="knurl analysis band is not"):
        _reloaded_collar(monkeypatch, shaft, "KNURL_INTERFERENCE", (0.0254, 0.0762))


def test_fitted_rear_face_reacts_on_actual_f_at_every_printed_corner(
    monkeypatch,
) -> None:
    bore_r = (collar.BORE_DIA + max(collar.BORE_DIA_BAND)) / 2.0
    # The pressed collar follows the knurl's crests: its rear mouth spends the
    # bore, its edge break, the knurl's runout and the tooth spaces' TIR.
    inner = (
        bore_r
        + collar.BORE_EDGE_BREAK_MAX
        + shaft.KNURL_TOTAL_RUNOUT / 2.0
        + shaft.TOOTH_SPACE_RUNOUT_TIR_MM / 2.0
    )
    assert collar.BORE_EDGE_BREAK_MAX == pytest.approx(0.254)
    assert collar.FRONT_BEARING_INNER_RADIUS_MAX == pytest.approx(inner)
    assert inner == pytest.approx(3.49885, abs=1e-6)
    areas = [
        shaft.gear_bearing_area_lower(profile, inner)
        for profile in shaft.manufactured_profiles()
    ]
    assert areas and min(areas) > 0.0
    assert collar.FRONT_BEARING_AREA_MIN == pytest.approx(min(areas))
    assert collar.BODY_REAR_FACE_FROM_F == 0.0
    assert (collar.LENGTH_FITTED_MIN, collar.LENGTH_FITTED_MAX) == (2.794, 3.9116)
    assert collar.BODY_BLANK_LENGTH_MIN >= (
        collar.LENGTH_FITTED_MAX + collar.FACING_ALLOWANCE
    )
    assert "REAR FACE TO FIT, SEATED ON MHA-PD-08 15T FRONT FACE" in collar.BODY_LENGTH_CALLOUT
    # A larger tooth-space runout consumes all real tooth-end support.
    with pytest.raises(
        AssertionError, match="collar rear face has no actual gear support"
    ):
        _reloaded_collar(monkeypatch, shaft, "TOOTH_SPACE_RUNOUT_TIR_MM", 3.0)


def test_thread_blank_lies_inside_the_2a_major() -> None:
    """Single-point 1/4-20 UNC-2A on a blank inside .2408..2489; the class
    governs the blank, which prints only as a three-place reference."""
    blank = shaft.THREAD_BLANK_LIMITS
    assert _stud_places("ThreadBlankDia") == 3
    assert blank == pytest.approx(MAJOR_2A)
    assert blank[0] < shaft.THREAD_BLANK_DIA < blank[1]
    # The tip chamfer still runs 45 degrees down to the basic minor.
    basic_minor = BASIC_MAJOR - 1.082532 * PITCH
    assert shaft.THREAD_BLANK_DIA - 2.0 * shaft.TIP_CHAMFER == pytest.approx(
        basic_minor
    )
    # The knurl's smallest crest stands above the largest 2A stud: the stud
    # passes the collar's bore and only the knurl presses.
    assert shaft.KNURL_DIA_MIN > MAJOR_2A[1]


def test_relief_keeps_the_single_point_exit_below_the_thread_root() -> None:
    """R9-53: the relief separates the knurl from the full thread at the
    printed worst case, its floor below the thread-root estimate and the nut's
    smallest minor, without a die-lead minimum."""
    knurl_max = _limits(shaft.KNURL_FRONT_FROM_F, shaft.KNURL_FRONT_FROM_F_PLACES)[1]
    thread_end_min = _limits(shaft.PLAIN_CORE, shaft.PLAIN_CORE_PLACES)[0]
    assert thread_end_min - knurl_max == pytest.approx(shaft.RELIEF_WIDTH_MIN)
    assert thread_end_min - knurl_max == pytest.approx(2.54)  # .100
    relief_max = _limits(shaft.RELIEF_DIA, _stud_places("ReliefDia"))[1]
    assert relief_max == pytest.approx(4.445)  # .170 +.005
    assert relief_max < ROOT_2A_MIN < MINOR_2B_MIN
    assert shaft.THREAD_ROOT_2A_MIN == pytest.approx(ROOT_2A_MIN)
    # Negative control: Ø.18 at the .XXX row would stand above the
    # conservative deepest 1/4-20 thread-root estimate.
    assert 0.18 * INCH + printed_band_mm(3, unit=shaft.UNIT) > ROOT_2A_MIN


def test_thumbnut_runs_clear_of_the_knurl_at_the_rearward_stop(
    monkeypatch,
) -> None:
    """At the shortest fitted body with its rear face on F and the shortest
    pilot, the nut's seat stands clear of the longest knurl, which itself
    ends inside the shortest body; the nut's thread runs only on full thread
    or relief."""
    seat = collar.LENGTH_FITTED_MIN
    nut_seat = seat + collar.PILOT_LENGTH_FITTED_MIN
    knurl_max = _limits(shaft.KNURL_FRONT_FROM_F, shaft.KNURL_FRONT_FROM_F_PLACES)[1]
    assert nut_seat - knurl_max == pytest.approx(collar.NUT_KNURL_STEP_AIR)
    assert nut_seat - knurl_max == pytest.approx(3.0048)
    assert collar.KNURL_BODY_INSET_MIN == pytest.approx(
        seat - collar.BORE_EDGE_BREAK_MAX - knurl_max, abs=1e-9
    )
    assert collar.KNURL_BODY_INSET_MIN >= -1e-9
    assert collar.NUT_RELIEF_RADIAL_AIR == pytest.approx(
        (MINOR_2B_MIN - _limits(shaft.RELIEF_DIA, _stud_places("ReliefDia"))[1]) / 2.0
    )
    # Negative control: a knurl .010 longer reaches the pilot's thin wall.
    with pytest.raises(AssertionError, match="knurl's press reaches the pilot's thin wall"):
        _reloaded_collar(
            monkeypatch, shaft, "KNURL_FRONT_FROM_F", shaft.KNURL_FRONT_FROM_F + 0.254
        )


def test_thumbnut_engages_one_and_a_half_diameters_over_the_travel(
    monkeypatch,
) -> None:
    """Full stud thread inside the nut's full thread at every accepted setting:
    the forward end is the shortest tip (or the deepest cut below the shortest
    nut's rim) less a pitch, inside the rim's countersink; the rear end the
    nut's seat countersink on the longest fitted pilot (R9-70: the nut seats
    on the collar's pilot, not the T24), or the shortest stud's full-thread
    end; each countersink's loss counted from the tap drill at its smallest
    printed angle (R9-63). Least 10.26236 at the shortest fitted body."""
    tip_min = _limits(shaft.TIP_STATION, shaft.TIP_STATION_PLACES)[0]
    thread_end_max = _limits(shaft.PLAIN_CORE, shaft.PLAIN_CORE_PLACES)[1]
    nut_min = _limits(nut.OVERALL_LENGTH, nut.OVERALL_LENGTH_PLACES, nut.UNIT)[0]
    assert nut_min == pytest.approx(nut.OVERALL_LENGTH + nut.OVERALL_LENGTH_LO)
    pilot = (collar.PILOT_LENGTH_FITTED_MIN, collar.PILOT_LENGTH_FITTED_MAX)
    assert pilot[0] - (removable.PLATE + min(removable.PLATE_BAND)) == (
        pytest.approx(min(collar.PILOT_PROUD_RANGE))
    )
    cut_deepest = collar.STUD_CUT_BELOW_RIM[1]
    # Recompute each countersink's thread loss from its actual printed form,
    # including dish depth and the angular row instead of trusting losses.
    # The sheet prints the 45 deg half-angle under the title block's row.
    angular_row = angular_band_deg()
    half_min = 45.0 - angular_row
    assert angular_row == 1.0
    assert nut.CSK_HALF_ANGLE_MIN == pytest.approx(half_min)
    rear_loss = (
        (nut.CSK_DIA - nut.TAP_DRILL_DIA) / 2.0
        / math.tan(math.radians(half_min))
    )
    front_loss = (
        nut.DISH_DEPTH
        + printed_band_mm(nut.DISH_DEPTH_PLACES, unit=nut.UNIT)
        + rear_loss
    )
    assert nut.REAR_THREAD_LOSS == pytest.approx(rear_loss)
    assert nut.FRONT_THREAD_LOSS == pytest.approx(front_loss)

    def engagement(seat: float) -> float:
        rim = seat + pilot[0] + nut_min
        tip = min(tip_min, rim - cut_deepest)
        front = min(tip - PITCH, rim - front_loss)
        rear = max(seat + pilot[1] + rear_loss, thread_end_max)
        return front - rear

    settings = [
        collar.LENGTH_FITTED_MIN
        + (collar.LENGTH_FITTED_MAX - collar.LENGTH_FITTED_MIN) * i / 100.0
        for i in range(101)
    ]
    worst = min(engagement(seat) for seat in settings)
    assert worst == pytest.approx(10.26236, abs=1e-5)
    assert worst >= ENGAGEMENT_FLOOR
    assert collar.THUMBNUT_ENGAGEMENT_WORST == pytest.approx(worst)
    # Negative control: a stud tip 4 shorter leaves less than 1.5 D.
    with pytest.raises(AssertionError, match="MHA-PD-13 thumbnut / MHA-PD-08 stud"):
        _reloaded_collar(monkeypatch, shaft, "TIP_STATION", shaft.TIP_STATION - 4.0)


def test_printed_countersink_angle_reaches_the_engagement_refusal(monkeypatch) -> None:
    """A shallower accepted cone removes real full thread; it cannot be nominal."""
    with monkeypatch.context() as patch:
        wider = _reloaded_nut(patch, 2.0)
        loss = (
            (wider.CSK_DIA - wider.TAP_DRILL_DIA) / 2.0
            / math.tan(math.radians(43.0))
        )
        assert wider.CSK_HALF_ANGLE_MIN == 43.0
        assert wider.REAR_THREAD_LOSS == pytest.approx(loss)
        assert wider.REAR_THREAD_LOSS > nut.REAR_THREAD_LOSS
        patch.setattr(nut, "FRONT_THREAD_LOSS", wider.FRONT_THREAD_LOSS)
        perturbed = _reloaded_collar(patch, nut, "REAR_THREAD_LOSS", loss)
        assert ENGAGEMENT_FLOOR < perturbed.THUMBNUT_ENGAGEMENT_WORST
        assert perturbed.THUMBNUT_ENGAGEMENT_WORST < collar.THUMBNUT_ENGAGEMENT_WORST
    with monkeypatch.context() as patch:
        shallow = _reloaded_nut(patch, 40.0)
        assert shallow.CSK_HALF_ANGLE_MIN == 5.0
        patch.setattr(nut, "FRONT_THREAD_LOSS", shallow.FRONT_THREAD_LOSS)
        with pytest.raises(AssertionError, match="MHA-PD-13 thumbnut / MHA-PD-08 stud"):
            _reloaded_collar(patch, nut, "REAR_THREAD_LOSS", shallow.REAR_THREAD_LOSS)


def test_native_placement_seats_the_collar_rear_on_f() -> None:
    """Saved nominal poses, not a claim that native mates have been observed.
    The .126 collar's rear stands on F; the facing's remainder is air between
    the wheel's rear and the collar's front, never an overlap, and the fitted
    body is in its window."""
    import build_pd_paper_drive_assembly as assembly

    assert assembly.KNOB_COLLAR_REAR_Z == pytest.approx(assembly.KNOB_SHAFT_Z0)
    assert assembly.KNOB_COLLAR_REAR_Z == pytest.approx(
        assembly.KNOB_COLLAR_Z0 + collar.LENGTH
    )
    assert assembly.KNOB_COLLAR_SEAT_Z == pytest.approx(removable.SEAT_FACE_Z)
    # #3902: the .126 collar's front stands .0184 behind the chain-plane seat.
    assert assembly.KNOB_COLLAR_FRONT_GAP == pytest.approx(0.0184)
    assert assembly.KNOB_COLLAR_Z0 - removable.SEAT_FACE_Z == pytest.approx(
        assembly.KNOB_COLLAR_FRONT_GAP
    )
    # The remainder comes out of the wheel's float under the nut.
    assert assembly.THUMBNUT_AIR > 0.0
    assert assembly.THUMBNUT_AIR == pytest.approx(
        collar.PILOT_PROUD - assembly.KNOB_COLLAR_FRONT_GAP
    )
    assert (
        collar.LENGTH_FITTED_MIN
        <= assembly.KNOB_COLLAR_FITTED_LENGTH
        <= collar.LENGTH_FITTED_MAX
    )


def test_both_retained_drive_pin_poses_follow_the_integral_shaft_clock() -> None:
    """The two real dowels follow the spun collar holes; their tips face forward."""
    import build_pd_paper_drive_assembly as assembly

    angle = math.radians(assembly.THIRD_PHASE_DEG)
    c, s = math.cos(angle), math.sin(angle)
    expected_stack = ((c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0))
    expected_pin = ((c, s, 0.0), (0.0, 0.0, -1.0), (-s, c, 0.0))
    for actual, expected in zip(
        assembly.KNOB_FRONT_STACK_ROT, expected_stack, strict=True
    ):
        assert actual == pytest.approx(expected)
    for actual, expected in zip(
        assembly.KNOB_DRIVE_PIN_ROT, expected_pin, strict=True
    ):
        assert actual == pytest.approx(expected)

    assert len(assembly.KNOB_DRIVE_PIN_XY) == 2
    for (x, y), side in zip(assembly.KNOB_DRIVE_PIN_XY, (1.0, -1.0), strict=True):
        assert (x, y) == pytest.approx(
            (
                assembly.KNOB_SHAFT_XY[0] - side * collar.PIN_CIRCLE_RADIUS * s,
                assembly.KNOB_SHAFT_XY[1] + side * collar.PIN_CIRCLE_RADIUS * c,
            )
        )
        assert math.hypot(
            x - assembly.KNOB_SHAFT_XY[0], y - assembly.KNOB_SHAFT_XY[1]
        ) == pytest.approx(collar.PIN_CIRCLE_RADIUS)
    tip_z = assembly.KNOB_DRIVE_PIN_Z0 - assembly.KNOB_PIN.LENGTH
    assert tip_z == pytest.approx(assembly.KNOB_COLLAR_Z0 - collar.DRIVE_PIN_PROUD)
    assert assembly.REMOVABLE_Z0 < tip_z < removable.SEAT_FACE_Z

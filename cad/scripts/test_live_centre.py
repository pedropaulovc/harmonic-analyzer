"""_live_centre: the tailstock centre's envelope comes from its shop record and
grows point, nose, body toward the tailstock."""

from __future__ import annotations

import pytest

import _live_centre

CENTRE = _live_centre.LiveCentre(
    point_angle_deg=60.0,
    point_dia_in=0.47,
    point_projection_in=1.73,
    nose_dia_in=1.02,
    body_dia_in=2.05,
)
MOUTH = 0.125
SEAT = MOUTH / 2 / 0.5773502691896257  # tip's depth below the end face


def test_the_record_loads_point_nose_body_widening() -> None:
    centre = _live_centre.load()
    assert 0 < centre.point_dia_in < centre.nose_dia_in < centre.body_dia_in
    assert centre.point_projection_in > 0


def test_an_empty_inventory_is_not_replaced_by_the_repository_one() -> None:
    with pytest.raises(KeyError):
        _live_centre.load({})


def test_envelope_is_the_hole_mouth_at_the_face_then_nose_then_body() -> None:
    assert CENTRE.radius_at(0.0, MOUTH) == pytest.approx(MOUTH / 2)
    point_base = CENTRE.point_dia_in / 2 / 0.5773502691896257 - SEAT
    assert CENTRE.radius_at(point_base - 1e-6, MOUTH) < CENTRE.point_dia_in / 2
    # Past the point's base the nose counts at its largest diameter: its
    # taper is unpublished, so the envelope never undercuts it.
    assert CENTRE.radius_at(point_base + 1e-6, MOUTH) == CENTRE.nose_dia_in / 2
    body_face = CENTRE.point_projection_in - SEAT
    assert CENTRE.radius_at(body_face - 1e-6, MOUTH) == CENTRE.nose_dia_in / 2
    assert CENTRE.radius_at(body_face, MOUTH) == CENTRE.body_dia_in / 2


def test_a_tool_clear_of_the_nose_fouls_once_it_reaches_the_body() -> None:
    radius = 0.75  # outside the nose, inside the body
    body_face = CENTRE.point_projection_in - SEAT
    assert CENTRE.clearance_in(body_face - 0.01, radius, MOUTH) > 0
    assert CENTRE.clearance_in(body_face + 0.01, radius, MOUTH) < 0


def test_a_tool_still_over_the_work_sees_only_the_seated_point() -> None:
    assert CENTRE.clearance_in(-0.5, 0.1, MOUTH) == pytest.approx(0.1 - MOUTH / 2)


def test_a_turning_tool_at_the_face_fouls_the_nose_past_the_point() -> None:
    # A 3/8 in wide tool, point at the end face, trailing edge rising at 30
    # degrees: clear of the point's cone, but its body reaches the nose.
    assert CENTRE.tool_clearance_in(0.0, 0.10, 0.375, 30.0, MOUTH) < 0
    # The same tool's point alone (no width) only meets the hole's mouth.
    assert CENTRE.tool_clearance_in(0.0, 0.10, 0.0, 30.0, MOUTH) == pytest.approx(
        0.10 - MOUTH / 2
    )


def test_a_step_inside_the_tool_span_decides_not_its_ends() -> None:
    # A rising edge spanning the body's face: both ends clear more than the
    # step itself, where the body starts .2 in behind the tool's point.
    body_face = CENTRE.point_projection_in - SEAT
    room = CENTRE.tool_clearance_in(body_face - 0.2, 1.1, 0.4, 30.0, MOUTH)
    rise = 0.2 * 0.5773502691896257
    assert room == pytest.approx(1.1 + rise - CENTRE.body_dia_in / 2)


def test_a_tool_wholly_over_the_work_cannot_meet_the_centre() -> None:
    assert CENTRE.tool_clearance_in(-0.5, 0.05, 0.3, 30.0, MOUTH) == float("inf")


@pytest.mark.parametrize("mouth", [0.47, 0.6, 0.0])
def test_a_centre_hole_that_cannot_seat_the_point_is_refused(mouth) -> None:
    with pytest.raises(ValueError):
        CENTRE.radius_at(0.0, mouth)


def test_a_negative_tool_width_is_refused_not_reported_clear() -> None:
    with pytest.raises(ValueError):
        CENTRE.tool_clearance_in(0.0, 0.1, -0.375, 30.0, MOUTH)


@pytest.mark.parametrize("mouth", [0.1, 0.125, 0.15625, 0.1875, 0.25, 0.3125])
def test_a_rising_tool_spanning_a_step_is_tightest_on_its_wider_side(mouth) -> None:
    # The tool's edge rises toward the tailstock, so both of its ends clear
    # more than the step: only the step, read on its wider side, gives this
    # room, whatever the seat depth's rounding.
    seat = mouth / 2 / 0.5773502691896257
    for step, wider in (
        (CENTRE.point_dia_in / 2 / 0.5773502691896257, CENTRE.nose_dia_in / 2),
        (CENTRE.point_projection_in, CENTRE.body_dia_in / 2),
    ):
        room = CENTRE.tool_clearance_in(step - seat - 0.1, 1.2, 0.2, 30.0, mouth)
        assert room == pytest.approx(1.2 + 0.1 * 0.5773502691896257 - wider)

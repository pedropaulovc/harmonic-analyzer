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

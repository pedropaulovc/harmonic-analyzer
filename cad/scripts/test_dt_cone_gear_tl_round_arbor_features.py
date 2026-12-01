"""Feature-export declarations of the round cutting arbor kit's turned parts.

MHA-DT-03-TL-07 (the round arbor, prechips ``turned_shaft``) and MHA-DT-03-TL-08
(its backing collar, ``turned_bush``) declare their turned faces in their own
model frames. These tests build each face from the parts' spec constants and
prove exactly one declared feature owns it (the groove's floor and the pilot
share Ø.22, so each is told apart by the station its face spans), and that
the bands are the printed ones.
"""

from __future__ import annotations

import pytest

import dt_cone_gear_tl_round_arbor_collar_spec as collar
import dt_cone_gear_tl_round_arbor_spec as arbor
import export_features
from _gtol_face import SURFACE_CYLINDER, SURFACE_PLANE, SURFACE_TORUS, FaceGeometry

IN = 25.4
_Z = (0.0, 0.0, 1.0)
_MINUS_Z = (0.0, 0.0, -1.0)


def _plane(normal: tuple[float, float, float], offset_mm: float) -> FaceGeometry:
    point = tuple(value * offset_mm / 1000 for value in normal)
    return FaceGeometry(None, SURFACE_PLANE, (*normal, *point), normal, ())


def _cylinder(dia_mm: float, z0_mm: float, z1_mm: float) -> FaceGeometry:
    r = dia_mm / 2000
    return FaceGeometry(
        None,
        SURFACE_CYLINDER,
        (0.0, 0.0, 0.0, *_Z, r),
        None,
        (-r, -r, z0_mm / 1000, r, r, z1_mm / 1000),
    )


def _torus(major_mm: float, minor_mm: float, z_mm: float) -> FaceGeometry:
    return FaceGeometry(
        None,
        SURFACE_TORUS,
        (0.0, 0.0, z_mm / 1000, *_Z, major_mm / 1000, minor_mm / 1000),
        None,
        (),
    )


_GROOVE_END = arbor.SHOULDER_Z + arbor.SHOULDER_GROOVE_WIDTH
_FACES: dict[str, dict[str, FaceGeometry]] = {
    "dt_cone_gear_tl_round_arbor": {
        "datum_end": _plane(_MINUS_Z, 0.0),
        "far_end": _plane(_Z, arbor.ARBOR_END_Z),
        "shoulder": _plane(_Z, arbor.SHOULDER_Z),
        "outer": _cylinder(arbor.GRIP_DIA, 0.0, arbor.GRIP_LENGTH),
        "step_neck": _cylinder(arbor.STANDOFF_DIA, arbor.GRIP_LENGTH, arbor.SHOULDER_Z),
        "step_seat": _cylinder(arbor.SEAT_DIA, _GROOVE_END, arbor.SEAT_END_Z),
        "step_pilot": _cylinder(arbor.PILOT_DIA, arbor.SEAT_END_Z, arbor.PILOT_END_Z),
        "step_relief": _cylinder(
            arbor.RELIEF_DIA, arbor.PILOT_END_Z, arbor.RELIEF_END_Z
        ),
        "step_thread": _cylinder(
            arbor.THREAD_MAJOR, arbor.RELIEF_END_Z, arbor.ARBOR_END_Z
        ),
        "groove": _cylinder(arbor.SHOULDER_GROOVE_DIA, arbor.SHOULDER_Z, _GROOVE_END),
        "fillet_seat_end": _torus(
            arbor.PILOT_DIA / 2 + arbor.SEAT_END_R,
            arbor.SEAT_END_R,
            arbor.SEAT_END_Z + arbor.SEAT_END_R,
        ),
    },
    "dt_cone_gear_tl_round_arbor_collar": {
        "datum_end": _plane(_MINUS_Z, 0.0),
        "far_end": _plane(_Z, collar.LENGTH),
        "outer": _cylinder(collar.OUTER_DIA, 0.0, collar.LENGTH),
        "bore": _cylinder(collar.BORE, 0.0, collar.LENGTH),
    },
}


@pytest.mark.parametrize("stem", sorted(_FACES))
def test_each_face_has_exactly_one_owner(stem: str) -> None:
    assert stem in export_features.SUPPORTED_PARTS
    selectors = export_features.feature_selectors(stem, None)
    assert set(selectors) == set(_FACES[stem])
    for name, face in _FACES[stem].items():
        owners = [
            owner
            for owner, specs in selectors.items()
            if any(spec.matches(face) for spec in specs)
        ]
        assert owners == [name], name


def test_the_groove_floor_and_the_pilot_are_told_apart_by_station() -> None:
    selectors = export_features.feature_selectors("dt_cone_gear_tl_round_arbor", None)
    pilot_at_groove = _cylinder(arbor.PILOT_DIA, arbor.SHOULDER_Z, _GROOVE_END)
    assert any(spec.matches(pilot_at_groove) for spec in selectors["groove"])
    assert not any(spec.matches(pilot_at_groove) for spec in selectors["step_pilot"])


@pytest.mark.parametrize("stem", sorted(_FACES))
def test_the_diameters_tile_the_part_from_end_to_end(stem: str) -> None:
    features = export_features.requirement_manifest(stem)["features"]
    far = features["far_end"]
    assert far["length_from"] == "datum_end"
    assert far["length_nominal"] == pytest.approx(far["plane"]["value"])
    spans = sorted(
        feature["span"]
        for feature in features.values()
        if feature["kind"] == "diameter"
    )
    assert spans[0][0] == pytest.approx(0.0)
    assert spans[-1][1] == pytest.approx(far["length_nominal"])
    for (_, end), (start, _) in zip(spans, spans[1:], strict=False):
        assert start == pytest.approx(end)
    for feature in features.values():
        if "axis" in feature:
            assert feature["axis"] == [0.0, 0.0, 1.0]


def _inch(values: list[float]) -> list[float]:
    return [round(value / IN, 4) for value in values]


def test_printed_bands_are_the_sheets() -> None:
    features = export_features.requirement_manifest("dt_cone_gear_tl_round_arbor")[
        "features"
    ]
    assert _inch(features["far_end"]["length"]) == [2.55, 2.57]
    assert _inch(features["shoulder"]["station"]) == [1.74, 1.76]
    assert _inch(features["outer"]["dia"]) == [0.6, 0.62]
    assert _inch(features["outer"]["length"]) == [1.26, 1.28]
    assert _inch(features["step_neck"]["dia"]) == [0.39, 0.41]
    seat = features["step_seat"]
    assert seat["requirements"] == ["dia"]
    # Note 1's window over T024's .2510-.2518 bore: the largest bore less
    # the .0013 clearance, to the smallest bore.
    assert _inch(seat["dia"]) == [0.2505, 0.251]
    assert seat["mate"] == "MHA-DT-03-T024"
    assert _inch(features["step_pilot"]["dia"]) == [0.215, 0.225]
    assert _inch(features["step_relief"]["dia"]) == [0.107, 0.117]
    thread = features["step_thread"]
    assert thread["thread"] == "#8-32 UNC"
    assert thread["thread_process"] == "single_point"
    assert _inch(thread["dia"]) == [0.1571, 0.1631]
    assert _inch(thread["thread_length"]) == [0.31, 0.35]
    groove = features["groove"]
    assert _inch(groove["dia"]) == [0.21, 0.23]
    assert _inch(groove["width"]) == [0.01, 0.03]
    assert groove["corner_radius_max"] == pytest.approx(0.004 * IN)
    assert features["fillet_seat_end"]["radius_max"] == pytest.approx(0.010 * IN)

    ring = export_features.requirement_manifest("dt_cone_gear_tl_round_arbor_collar")[
        "features"
    ]
    assert _inch(ring["far_end"]["length"]) == [0.29, 0.31]
    assert _inch(ring["bore"]["dia"]) == [0.228, 0.232]
    assert ring["bore"]["thru"] is True
    assert _inch(ring["outer"]["dia"]) == [0.37, 0.39]
    assert ring["outer"]["callout"] == "STOCK OK"

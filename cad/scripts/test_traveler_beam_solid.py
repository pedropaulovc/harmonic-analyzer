"""Every beam.hold = "solid" declaration must be physically solid beneath the cut.

Issue #4269: declaring ``beam.hold = "solid"`` suppresses prechips'
``milling_deflection`` beam-bending screen. Setups over parallel gaps, spoked
windows, or cantilevered flanges must model their real bending span instead
(``between`` or ``cantilever``). Only setups audited as seated on continuous
solid metal directly beneath every cut remain in ``AUDITED_SOLID_BEAMS``.
"""

from __future__ import annotations

import tomllib

import pytest

import _process_plans

ALL_PLANS = sorted(
    path.parent.name for path in _process_plans.PROCESS_ROOT.glob("*/plan.toml")
)

# (stem, 1-based setup index, 1-based operation index inside setup or None)
# Audited in #4281 as sitting directly on solid steel/cast iron under the cut:
# - dt_cone_swing_platform S4 op#5/#7: blind drills over the 5th 1-2-3 block
#   directly supporting the spoil plate's pivot end.
# - fr_rocker_arm_support S2: uncut 3 x 8 x 8 in block seated flat on the
#   cast-iron mill table with all four foot holes clear of the middle T-slot.
AUDITED_SOLID_BEAMS: frozenset[tuple[str, int, int | None]] = frozenset(
    {
        ("dt_cone_swing_platform", 4, 5),
        ("dt_cone_swing_platform", 4, 7),
        ("fr_rocker_arm_support", 2, None),
    }
)


def solid_beam_locations(document: dict, stem: str) -> set[tuple[str, int, int | None]]:
    """Return every setup- or op-level location in ``document`` with ``beam.hold == 'solid'``."""
    found: set[tuple[str, int, int | None]] = set()
    for setup_idx, setup in enumerate(document.get("setups", ()), 1):
        beam = setup.get("beam")
        if isinstance(beam, dict) and beam.get("hold") == "solid":
            found.add((stem, setup_idx, None))
        for op_idx, op in enumerate(setup.get("operations", ()), 1):
            op_beam = op.get("beam")
            if isinstance(op_beam, dict) and op_beam.get("hold") == "solid":
                found.add((stem, setup_idx, op_idx))
    return found


def unaudited_solid_beams(
    document: dict,
    stem: str,
    audited: frozenset[tuple[str, int, int | None]] = AUDITED_SOLID_BEAMS,
) -> list[str]:
    """Return human-readable findings for every unaudited ``beam.hold == 'solid'``."""
    return [
        f"{stem} Setup {setup_idx}"
        f"{f' op#{op_idx}' if op_idx is not None else ''}: "
        'unaudited beam.hold = "solid"'
        for _stem, setup_idx, op_idx in sorted(
            solid_beam_locations(document, stem) - audited,
            key=lambda loc: (loc[0], loc[1], loc[2] or 0),
        )
    ]


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_no_plan_has_an_unaudited_solid_beam(stem: str) -> None:
    document = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    found = unaudited_solid_beams(document, stem)
    assert found == [], "\n".join(found)


def test_every_audited_solid_beam_entry_still_exists() -> None:
    observed: set[tuple[str, int, int | None]] = set()
    for stem in ALL_PLANS:
        document = tomllib.loads(
            _process_plans.plan_path(stem).read_text(encoding="utf-8")
        )
        observed |= solid_beam_locations(document, stem)
    assert observed == AUDITED_SOLID_BEAMS


def test_cam_fixture_s4_and_front_nut_s2_model_their_parallel_gaps() -> None:
    cam_fixture = tomllib.loads(
        _process_plans.plan_path("dt_cylinder_gear_tl_cam_fixture").read_text(
            encoding="utf-8"
        )
    )
    s4 = cam_fixture["setups"][3]
    assert s4["beam"]["axis"] == "y"
    assert s4["beam"]["hold"] == "between"
    assert s4["beam"]["supports_mm"] == [
        "{{process.parallel_thickness_mm}}",
        pytest.approx(82.55 - 3.175),
    ]
    cuts = {
        cut["name"]: cut
        for op in s4["operations"]
        for cut in op.get("milling_cuts", ())
    }
    for name in ("stub spot", "stub drill", "stub ream"):
        assert cuts[name]["stations_mm"] == ["{{cad.stub_hole_y_from_min_mm}}"]
    for name in ("pin spot", "pin drill", "pin ream"):
        assert cuts[name]["stations_mm"] == ["{{cad.clock_pin_hole_y_from_min_mm}}"]

    front_nut = tomllib.loads(
        _process_plans.plan_path("pd_transgear_front_nut").read_text(encoding="utf-8")
    )
    s2 = front_nut["setups"][1]
    assert s2["beam"]["axis"] == "y"
    assert s2["beam"]["hold"] == "between"
    assert s2["beam"]["supports_mm"] == [pytest.approx(3.175), pytest.approx(9.525)]
    nut_cuts = {
        cut["name"]: cut
        for op in s2["operations"]
        for cut in op.get("milling_cuts", ())
    }
    assert nut_cuts["spanner spot"]["stations_mm"] == [pytest.approx(6.35)]
    assert nut_cuts["spanner drill"]["stations_mm"] == [pytest.approx(6.35)]
    assert nut_cuts["spanner drill"]["phase"] == "finish"


def test_unaudited_setup_and_op_solid_beams_are_refused() -> None:
    document = {
        "setups": [
            {
                "beam": {"axis": "x", "hold": "solid"},
                "operations": [
                    {"beam": {"axis": "y", "hold": "solid"}},
                    {"beam": {"axis": "y", "hold": "between"}},
                ],
            }
        ]
    }
    assert unaudited_solid_beams(document, "synthetic") == [
        'synthetic Setup 1: unaudited beam.hold = "solid"',
        'synthetic Setup 1 op#1: unaudited beam.hold = "solid"',
    ]


def test_audited_solid_and_non_solid_beams_pass() -> None:
    document = {
        "setups": [
            {
                "beam": {"axis": "y", "hold": "between"},
                "operations": [{"beam": {"axis": "x", "hold": "solid"}}],
            },
            {"beam": "other", "operations": []},
        ]
    }
    assert (
        unaudited_solid_beams(
            document, "synthetic", audited=frozenset({("synthetic", 1, 1)})
        )
        == []
    )

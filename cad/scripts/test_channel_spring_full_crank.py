"""Offline contract: the channel spring stays on its catalogue branch over a
whole crank turn at every station the CAD builds, 0..amplitude.max_travel_mm
(#4668 option C: delegated ruling 2026-12-20, no precedent; owner review
on #2144).

The machine is one-sided: build_ch_channel_assembly refuses a negative
station, the error budget runs 0..d_max and the stick is graduated from the
pivot outward. The per-station seat check (_channel_spring_seats.channel_pose)
sees only the arm level; this sweeps the cam through a turn, with the hole
riding the lever as error_budget has it. The anchor's calibration back-out
(ch_vn_spring_hook_spec, one counted turn) lifts its eye and shortens the
spring, so the free-length check charges it in full; the length and load
ceilings are taken seated, where the spring is longest. The anchor is held at
the summing lever's rest, as the error budget's channel model holds it; the
anchor sits 40.6 mm from the knife edge, and the margins (14.05 mm over the
free length, 56.42 mm under the maximum extension, 7.47 N of the 17.75 N
maximum load at 81.96 mm) are what the lever's swing may take.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

import ch_vn_channel_spring_installed_spec as spring_part
import ch_vn_channel_spring_stock_geom as stock
import ch_vn_spring_hook_spec as hook
import error_budget as eb
import spring_mount_geom as mount

NOM = eb.nominal()
THETA = np.linspace(0.0, 2.0 * math.pi, 720, endpoint=False)
STATIONS = np.linspace(0.0, NOM.d_max, 89)


@pytest.fixture(scope="module")
def cycles() -> np.ndarray:
    return np.array([eb.channel_spring_lengths(THETA, float(d), NOM) for d in STATIONS])


def test_cycle_starts_at_the_installed_pose():
    """At crank home the rocker is level, so the swept length is the seat
    module's installed length at every station."""
    for d in (0.0, NOM.d_max / 2.0, NOM.d_max, -NOM.d_max):
        swept = float(eb.channel_spring_lengths(np.zeros(1), d, NOM)[0])
        assert swept == pytest.approx(mount.channel_pose(d).length_mm, abs=1e-6)


def test_channel_spring_stays_above_its_free_length_over_a_crank_turn(cycles):
    shortest = float(cycles.min())
    margin = shortest - hook.ADJUSTMENT_TRAVEL_MM - stock.FREE_LENGTH_MM
    assert margin > 0.0, (
        f"channel spring {shortest:.3f} mm less the {hook.ADJUSTMENT_TRAVEL_MM:.3f} mm "
        f"back-out is under its {stock.FREE_LENGTH_MM} mm free length (margin {margin:.3f} mm)"
    )


def test_channel_spring_stays_under_its_maximum_extension_and_load(cycles):
    longest = float(cycles.max())
    assert longest <= stock.MAX_LENGTH_MM, (
        f"channel spring {longest:.3f} mm is past its {stock.MAX_LENGTH_MM} mm maximum extension"
    )
    force = mount.channel_force_n(longest)
    assert force <= spring_part.MAXIMUM_LOAD_N, (
        f"channel spring pulls {force:.2f} N, past its {spring_part.MAXIMUM_LOAD_N:.2f} N maximum load"
    )


def test_station_floor_is_where_the_backed_out_spring_goes_slack():
    """The floor the website clamps negative stations to (#4668)."""
    floor = eb.channel_spring_station_floor(NOM, hook.ADJUSTMENT_TRAVEL_MM)
    assert -NOM.d_max < floor < 0.0

    def shortest(d: float) -> float:
        return (
            float(eb.channel_spring_lengths(THETA, d, NOM).min())
            - hook.ADJUSTMENT_TRAVEL_MM
        )

    assert shortest(floor) >= stock.FREE_LENGTH_MM
    assert shortest(floor - 0.01) < stock.FREE_LENGTH_MM

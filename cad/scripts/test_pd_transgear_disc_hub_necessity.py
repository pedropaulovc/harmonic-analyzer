"""MHA-PD-17's two perpendicularity frames, against the airs they spend.

#4372 (owner question timed out 2026-12-10; default applied to the spigot
end only; owner may reverse; no precedent; #2144): the spigot end prints
⊥ .002 A and the flange's rear face stays ⊥ .001 A. The necessity register
(config/necessity/pd-transgear-disc-hub.yaml N-06, N-07) quotes these airs;
this test derives each from the stacks, so its reasons are checked numbers.
"""

from __future__ import annotations

import pytest

import build_pd_paper_drive_assembly as ASSEMBLY
import pd_cluster_air as AIR
import pd_transgear_disc_hub_spec as HUB
import test_pd_collar_air_necessity as COLLAR

IN = 25.4
FLANGE = "hub flange rear face perpendicularity"
SPIGOT = "hub spigot end perpendicularity"


def _platen_with_spigot(frame_in: float) -> float:
    """The statistical platen air with the spigot end's frame at ``frame_in``."""
    terms = dict(ASSEMBLY.PLATEN_AIR.terms)
    terms[SPIGOT] *= frame_in * IN / HUB.SPIGOT_END_PERPENDICULARITY
    stack = AIR.AirStack(
        "platen air",
        ASSEMBLY.PLATEN_AIR.nominal_mm,
        terms,
        ASSEMBLY.DISC_PLATEN_AIR_MIN,
    )
    return stack.statistical_mm


def test_the_frames_print_the_ruled_values():
    assert HUB.SPIGOT_END_PERPENDICULARITY == pytest.approx(0.002 * IN)
    assert HUB.FLANGE_FACE_PERPENDICULARITY == pytest.approx(0.001 * IN)


@pytest.mark.parametrize(
    ("frame_in", "air", "clears"),
    ((0.002, 0.0860, True), (0.0035, 0.0438, True), (0.004, 0.0253, False)),
)
def test_spigot_end_frame_is_bounded_by_the_platen_air(frame_in, air, clears):
    """N-07: the spigot end's squareness tilts the disc toward the platen."""
    assert _platen_with_spigot(frame_in) == pytest.approx(air, abs=5e-5)
    assert (_platen_with_spigot(frame_in) >= ASSEMBLY.DISC_PLATEN_AIR_MIN) is clears


@pytest.mark.parametrize(
    ("features", "air"),
    (
        ((COLLAR.HUB_STATION, COLLAR.SLEEVE_COCK), 0.1003),
        ((COLLAR.SEAT, COLLAR.SLEEVE_COCK), 0.0948),
    ),
)
def test_flange_frame_at_002_closes_the_d21_pairs(monkeypatch, features, air):
    """N-06: the flange term is in the collar air D21 shares (not feeler-
    accepted at MHA-PD-00); at .002 the pairs D21 allows close the floor."""
    assert FLANGE not in AIR.ASSEMBLY_ACCEPTED_COLLAR_SOURCES
    assert COLLAR._opened(*features) >= AIR.COLLAR_AIR_MIN
    terms = dict(AIR.COLLAR_AIR.terms)
    terms[FLANGE] *= 2.0
    monkeypatch.setattr(
        AIR,
        "COLLAR_AIR",
        AIR.AirStack(
            AIR.COLLAR_AIR.name, AIR.COLLAR_AIR.nominal_mm, terms, AIR.COLLAR_AIR_MIN
        ),
    )
    assert COLLAR._opened(*features) == pytest.approx(air, abs=5e-5)
    assert COLLAR._opened(*features) < AIR.COLLAR_AIR_MIN

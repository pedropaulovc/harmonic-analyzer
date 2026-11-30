"""The collar-to-disc air is one budget shared by four tight features.

Delegated ruling D21 (2026-11-25, Main, no precedent; owner review #2144):
the MHA-PD-17 spigot length opened to the title block spends part of the
air; the MHA-PD-28 hub face station and MHA-PD-00's seat feeler stay tight
by accept entries beside the MHA-PD-10 sleeve's Ø.126 REAM. Since the owner
ruling 2026-11-30 (#3902, design F) the sleeve's is the cluster's one running
bore in the budget: each of the three opens alone or with one other, and all
three opened together close the air under its floor. The register and the two
accept entries quote these airs; this test derives every one of them from
``pd_cluster_air``, so a reason there is a checked number, not a narrated one
(#3528: an earlier probe read 0.1105 mm for all five then tight features
opened at once by patching the modules in the wrong order).
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
import yaml

import pd_cluster_air as AIR
import pd_transgear_disc_hub_geometry as HUB_GEOMETRY
import transgear_cluster_fit as FIT
from _printed_tolerance import printed_band_mm

CONFIG = Path(__file__).resolve().parents[1] / "config"
LOOSER = 0.002 * 25.4  # rule 4's necessity test: the feature .002 in loose

HUB_STATION = FIT.PH[0]
SEAT = FIT.PS[0]
SLEEVE_COCK = "sleeve cocking on the pin"


def _opened(*features: str) -> float:
    """The statistical collar air with each named feature .002 looser."""
    terms = dict(AIR.COLLAR_AIR.terms)
    for feature in features:
        if feature in (HUB_STATION, SEAT):
            # A printed band and a feeler limit: the term is the band itself.
            terms[feature] += LOOSER
            continue
        # The running bore: its diametral clearance on the pin grows by .002
        # and the sleeve cocks over the same span.
        assert feature == SLEEVE_COCK
        clearance = AIR.SLEEVE.BORE_DIAMETRAL_CLEARANCE[1]
        span = clearance / math.tan(AIR.SLEEVE_COCK)
        assert terms[feature] == pytest.approx(AIR.SLEEVE_COCK * AIR.DISC_TILT_LEVER)
        terms[feature] = math.atan((clearance + LOOSER) / span) * AIR.DISC_TILT_LEVER
    return AIR.AirStack("collar air, opened", FIT.M_FWD_NOMINAL, terms, AIR.COLLAR_AIR_MIN).statistical_mm


# (features opened .002, the air in mm, whether it clears the floor)
CASES = (
    ((), 0.2111, True),
    ((HUB_STATION,), 0.1991, True),
    ((SEAT,), 0.1933, True),
    ((HUB_STATION, SEAT), 0.1822, True),
    ((SLEEVE_COCK,), 0.1274, True),
    ((HUB_STATION, SLEEVE_COCK), 0.1153, True),
    ((SEAT, SLEEVE_COCK), 0.1096, True),
    ((HUB_STATION, SEAT, SLEEVE_COCK), 0.0984, False),
)


@pytest.mark.parametrize(("features", "air", "clears"), CASES)
def test_collar_air_with_each_tight_feature_opened(features, air, clears):
    assert AIR.COLLAR_AIR_MIN == pytest.approx(0.1016)
    assert _opened(*features) == pytest.approx(air, abs=5e-5)
    assert (_opened(*features) >= AIR.COLLAR_AIR_MIN) is clears


def test_spigot_length_is_at_the_title_block():
    """The spigot spends the air at the title block. The hub face station
    could follow it there (0.1768); what the floor refuses is the three tight
    features opened together (CASES)."""
    title_block = printed_band_mm(3, unit=HUB_GEOMETRY.UNIT)
    assert HUB_GEOMETRY.SPIGOT_LENGTH_BAND == pytest.approx(title_block)
    assert AIR.COLLAR_AIR.terms[FIT.SP[0]] == pytest.approx(title_block)
    terms = {**AIR.COLLAR_AIR.terms, HUB_STATION: title_block}
    both = AIR.AirStack("both lengths at the title block", FIT.M_FWD_NOMINAL, terms, AIR.COLLAR_AIR_MIN)
    assert both.statistical_mm == pytest.approx(0.1768, abs=5e-5)
    assert both.statistical_mm >= AIR.COLLAR_AIR_MIN


def _text(value: float) -> str:
    return f"{value:.4f}"


def _necessity(stem: str, entry_id: str) -> str:
    data = yaml.safe_load((CONFIG / "necessity" / f"{stem}.yaml").read_text(encoding="utf-8"))
    (entry,) = (e for e in data["necessity"] if e["id"] == entry_id)
    return entry["source"]


def _exception(path: Path, entry_id: str) -> str:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    (package,) = data.values() if "machinist_exceptions" not in data else (data,)
    (entry,) = (e for e in package["machinist_exceptions"] if e["id"] == entry_id)
    assert entry["kind"] == "accept"
    return entry["reason"]


def test_the_register_quotes_the_derived_airs():
    """The sleeve REAM's register entry gives the air with its bore opened."""
    source = _necessity("pd-transgear-feed-pinion", "N-01")
    assert _text(_opened()) in source
    assert _text(_opened(SLEEVE_COCK)) in source
    assert _text(AIR.COLLAR_AIR_MIN) in source


def test_the_accept_entries_quote_the_shared_budget():
    """The two features that stay tight by ruling say so with the numbers:
    alone, together, and each with the bore the air clears; all three opened
    together close it."""
    entries = (
        (CONFIG / "parts" / "pd-transgear-knob-bush.yaml", "RV-05", HUB_STATION),
        (CONFIG / "assemblies" / "pd-paper-drive.yaml", "PD-00-bush-seat-feeler", SEAT),
    )
    for path, entry_id, feature in entries:
        reason = _exception(path, entry_id)
        assert "delegated ruling 2026-11-25 (Main), no precedent" in reason
        assert "issues/2144" in reason
        assert "owner ruling 2026-11-30" in reason
        for opened in (
            (),
            (feature,),
            (HUB_STATION, SEAT),
            (feature, SLEEVE_COCK),
            (HUB_STATION, SEAT, SLEEVE_COCK),
        ):
            assert _text(_opened(*opened)) in reason, (entry_id, opened)
        assert _text(AIR.COLLAR_AIR_MIN) in reason

"""The tube frame column's bench traveler agrees with its drawing.

The column is the supplied DOM length: the bought pieces reach the sheet's
supply minimum and keep its section, the square check's feeler leaf is the
title block's 1° across the O.D., the loupe's divisions bracket the end
chamfer's leg band, and the cross holes and top end stay MHA-FR-00's.
"""

from __future__ import annotations

import math
import tomllib

import pytest

import _process_plans
import _shop_equipment
import export_features

STEM = "fr_tube_frame"
IN = 25.4


def _plan() -> dict:
    return tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))


def _features() -> dict:
    return export_features.requirement_manifest(STEM)["features"]


def test_the_bought_pieces_reach_the_supply_length_and_keep_the_section():
    p = _plan()["parameters"]
    blank = _features()["blank"]
    stock = _shop_equipment.load()["stock"]["1020-dom-tube-1x0120"]
    assert p["blank_length_in"] * IN == pytest.approx(stock["length_mm"])
    assert stock["length_mm"] >= blank["developed_length"]
    assert stock["od_mm"] == pytest.approx(blank["od"]) == pytest.approx(p["stock_od_in"] * IN)
    assert stock["wall_mm"] == pytest.approx(blank["wall"]) == pytest.approx(p["stock_wall_in"] * IN)
    assert stock["pieces"] >= _plan()["parameters"]["quantity"] + 1


def test_the_square_leaf_is_the_title_blocks_degree_across_the_od():
    p = _plan()["parameters"]
    od_in = _features()["blank"]["od"] / IN
    assert p["square_gap_in"] == pytest.approx(math.tan(math.radians(1.0)) * od_in, abs=0.001)


def test_the_loupe_divisions_sit_inside_the_chamfer_leg():
    p = _plan()["parameters"]
    low, high = _features()["end_chamfers"]["leg"]
    div = p["reticle_div_mm"]
    assert low <= p["reticle_accept_min_div"] * div
    assert p["reticle_accept_max_div"] * div <= high
    assert p["reticle_accept_min_div"] < p["reticle_aim_div"] < p["reticle_accept_max_div"]
    assert p["reticle_aim_div"] * div == pytest.approx(_features()["end_chamfers"]["leg_nominal"], abs=0.01)


def test_the_accepted_length_covers_the_filing_allowance():
    p = _plan()["parameters"]
    supply_in = _features()["blank"]["developed_length"] / IN
    assert p["accept_length_in"] == pytest.approx(round(supply_in + p["file_allowance_in"], 2))
    assert p["accept_length_in"] <= p["blank_length_in"]


def test_the_cross_holes_and_top_end_are_left_to_assembly():
    plan = _plan()
    assert _features()["cross_holes"]["made_at"] == "assembly"
    refs = {t["ref"] for t in plan["tools"]}
    assert not refs & {"drill-8", "transfer-punches"}

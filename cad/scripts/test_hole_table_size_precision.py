"""Hole-table SIZE cells printed at the hole-dimension precision (#4163)."""

from __future__ import annotations

import pytest

from _drawing_tables import full_precision_size

TAP_DRILL_4_40_MM = 2.2606  # .0890 in
CLEARANCE_5_16_MM = 7.9375  # .3125 in


def test_two_place_tap_drill_prints_at_three_places() -> None:
    cell = "<MOD-DIAM> .09 THRU ALL\r\n4-40 UNC - 2B THRU ALL"

    assert (
        full_precision_size(cell, (TAP_DRILL_4_40_MM,), unit="in", places=3)
        == "<MOD-DIAM> .089 THRU ALL\r\n4-40 UNC - 2B THRU ALL"
    )


def test_drill_is_picked_from_the_diameters_the_printed_value_rounds_from() -> None:
    diameters = (TAP_DRILL_4_40_MM, CLEARANCE_5_16_MM, TAP_DRILL_4_40_MM)

    assert (
        full_precision_size("<MOD-DIAM> .31 THRU ALL", diameters, unit="in", places=3)
        == "<MOD-DIAM> .313 THRU ALL"
    )


def test_two_holes_rounding_to_the_same_printed_value_is_an_error() -> None:
    # .0890 and .0860 in both print .09 at 2 places.
    with pytest.raises(ValueError, match="matches hole diameters"):
        full_precision_size(
            "<MOD-DIAM> .09 THRU ALL", (2.2606, 2.1844), unit="in", places=3
        )


def test_printed_value_with_no_selected_hole_is_an_error() -> None:
    with pytest.raises(ValueError, match=r"\[\]"):
        full_precision_size(
            "<MOD-DIAM> .20 THRU ALL", (TAP_DRILL_4_40_MM,), unit="in", places=3
        )


def test_millimetre_cell_keeps_its_leading_zero() -> None:
    assert (
        full_precision_size("<MOD-DIAM>2.3 THRU ALL", (2.2606,), unit="mm", places=2)
        == "<MOD-DIAM>2.26 THRU ALL"
    )
    assert (
        full_precision_size("<MOD-DIAM>0.9 THRU ALL", (0.889,), unit="mm", places=2)
        == "<MOD-DIAM>0.89 THRU ALL"
    )


def test_cell_without_a_drill_diameter_is_an_error() -> None:
    with pytest.raises(ValueError, match="no drill diameter"):
        full_precision_size("4-40 UNC - 2B THRU ALL", (2.2606,), unit="in", places=3)

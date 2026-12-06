"""Hole-table SIZE cells written at the hole-dimension precision (#4163)."""

from __future__ import annotations

import pytest

from _drawing_tables import HoleGeometry, full_precision_size, size_merge_runs

TAP_DRILL_4_40_MM = 2.2606  # .0890 in
CLEARANCE_5_16_MM = 7.9375  # .3125 in
SOCKET_MM = 25.5016  # 1.004 in
SOCKET_DEPTH_MM = 22.352  # .880 in


def _holes(*diameters: float, depths: tuple[float, ...] = ()) -> HoleGeometry:
    return HoleGeometry(diameters, depths)


def test_two_place_tap_drill_prints_at_three_places() -> None:
    cell = "<MOD-DIAM> .09 THRU ALL\r\n4-40 UNC - 2B THRU ALL"

    assert (
        full_precision_size(cell, _holes(TAP_DRILL_4_40_MM), unit="in", places=3)
        == "<MOD-DIAM> .089 THRU ALL\r\n4-40 UNC - 2B THRU ALL"
    )


def test_drill_is_picked_from_the_diameters_the_printed_value_rounds_from() -> None:
    holes = _holes(TAP_DRILL_4_40_MM, CLEARANCE_5_16_MM, TAP_DRILL_4_40_MM)

    assert (
        full_precision_size("<MOD-DIAM> .31 THRU ALL", holes, unit="in", places=3)
        == "<MOD-DIAM> .313 THRU ALL"
    )


def test_blind_socket_prints_diameter_and_depth_at_three_places() -> None:
    holes = _holes(SOCKET_MM, TAP_DRILL_4_40_MM, depths=(SOCKET_DEPTH_MM, 3.0))

    assert (
        full_precision_size(
            "<MOD-DIAM>1.00<HOLE-DEPTH>.88", holes, unit="in", places=3
        )
        == "<MOD-DIAM>1.004<HOLE-DEPTH>.880"
    )


def test_depth_is_never_taken_from_a_diameter() -> None:
    # 22.352 mm is a hole diameter here, not a cylinder length.
    with pytest.raises(ValueError, match=r"<HOLE-DEPTH>\.88"):
        full_precision_size(
            "<MOD-DIAM>1.00<HOLE-DEPTH>.88",
            _holes(SOCKET_MM, SOCKET_DEPTH_MM),
            unit="in",
            places=3,
        )


def test_two_holes_rounding_to_the_same_printed_value_is_an_error() -> None:
    # .0890 and .0860 in both print .09 at 2 places.
    with pytest.raises(ValueError, match=r"\['0\.086', '0\.089'\]"):
        full_precision_size(
            "<MOD-DIAM> .09 THRU ALL", _holes(2.2606, 2.1844), unit="in", places=3
        )


def test_printed_value_with_no_selected_hole_is_an_error() -> None:
    with pytest.raises(ValueError, match=r"\[\]"):
        full_precision_size(
            "<MOD-DIAM> .20 THRU ALL", _holes(TAP_DRILL_4_40_MM), unit="in", places=3
        )


def test_millimetre_cell_keeps_its_leading_zero() -> None:
    assert (
        full_precision_size("<MOD-DIAM>2.3 THRU ALL", _holes(2.2606), unit="mm", places=2)
        == "<MOD-DIAM>2.26 THRU ALL"
    )
    assert (
        full_precision_size("<MOD-DIAM>0.9 THRU ALL", _holes(0.889), unit="mm", places=2)
        == "<MOD-DIAM>0.89 THRU ALL"
    )


def test_cell_without_a_drill_diameter_is_an_error() -> None:
    with pytest.raises(ValueError, match="no drill diameter"):
        full_precision_size(
            "4-40 UNC - 2B THRU ALL", _holes(2.2606), unit="in", places=3
        )


def test_merged_native_rows_re_merge_only_where_they_print_alike() -> None:
    texts = {1: "a", 2: "a", 3: "a", 4: "b", 5: "b", 6: "c", 7: "c"}

    # Rows 6-7 print alike but were not merged natively; row 4 starts a new run.
    assert size_merge_runs(texts, merged={1, 2, 3, 4, 5}) == [(1, 3), (4, 5)]
    assert size_merge_runs(texts, merged={1, 3}) == []

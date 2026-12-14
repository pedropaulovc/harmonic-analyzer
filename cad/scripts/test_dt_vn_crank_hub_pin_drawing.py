"""Offline release contracts for the MHA-DT-VN-59 axial arm-to-hub seam pin."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import _config
import dt_crank_hub_geometry as geometry
import dt_vn_crank_hub_pin_spec as pin_spec
import draw_dt_vn_crank_hub_pin as drawing
from _drawing_registry import DRAWINGS_BY_NAME


def test_pin_is_the_98381a487_dowel_cut_shorter_than_the_seam() -> None:
    # McMaster-Carr 98381A487: 5/32 x 1/2 alloy-steel dowel, +.0001/+.0003.
    assert pin_spec.PIN_DIA == pytest.approx(5 / 32 * 25.4)
    # Bonded in the 5/32 drilled seam (fit audit 2026-11-23,
    # MHA-DT-06_DT-31.seam_pin): the widest gap stays inside LOCTITE 638's.
    assert 0.0 < geometry.SEAM_HOLE_DIA_MAX - pin_spec.PIN_DIA <= 0.25
    assert pin_spec.PIN_LEN < 0.5 * 25.4
    assert pin_spec.PIN_LEN < geometry.SEAM_DEPTH
    assert _config.parts("dt-vn-crank-hub-pin")["supplier_skus"] == [pin_spec.SKU]


def test_six_oclock_seam_leaves_the_u27_web_without_a_matched_check() -> None:
    assert geometry.SEAM_WEB_WORST_MM >= geometry.WALL_TARGET_MM
    assert len(pin_spec.DRAWING_NOTES.splitlines()) <= 4
    assert "KEEP FACTORY CHAMFERED END." in pin_spec.DRAWING_NOTES
    assert "GRIND TO LENGTH" not in pin_spec.DRAWING_NOTES
    assert _config.parts("dt-vn-crank-hub-pin")["finish"] == "ground end, oiled"


def test_drawing_registry_and_native_dimensions_are_complete() -> None:
    assert DRAWINGS_BY_NAME["dt_vn_crank_hub_pin"].script == Path(drawing.__file__).resolve()
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-vn-crank-hub-pin.SLDDRW")
    assert set(drawing.RIGHT_KEEP) == set().union(*pin_spec.DRAWING_DIMENSIONS.values())
    # The bought diameter prints as the supplier's fraction; the cut length
    # at the title block's .XX.
    assert set(pin_spec.STOCK_FRACTION_DIMENSIONS) == {"PinDia"}
    assert pin_spec.DRAWING_PRECISION_BY_NAME["PinLen"] == 2
    assert pin_spec.PIN_LEN == pytest.approx(round(pin_spec.PIN_LEN / 25.4, 2) * 25.4)


def test_factory_chamfer_matches_asme_b18_8_2_and_stays_undimensioned() -> None:
    import math
    import build_dt_vn_crank_hub_pin as builder

    # ASME B18.8.2 hardened ground machine dowel pin, 5/32 in nominal:
    # point diameter 0.140..0.150 in, point angle 4..16 deg.
    assert (
        pin_spec.FACTORY_CHAMFER_POINT_DIA_MIN
        <= pin_spec.FACTORY_CHAMFER_POINT_DIA
        <= pin_spec.FACTORY_CHAMFER_POINT_DIA_MAX
    )
    assert 4.0 <= pin_spec.FACTORY_CHAMFER_DEG <= 16.0
    assert 0.0 < pin_spec.FACTORY_CHAMFER_LEN < pin_spec.PIN_LEN
    # Chamfer stays an undimensioned REF supplier feature on the sheet.
    assert pin_spec.DRAWING_DIMENSIONS == {"PinProfile": {"PinDia", "PinLen"}}
    plain_volume = math.pi * (pin_spec.PIN_DIA / 2.0) ** 2 * pin_spec.PIN_LEN
    assert 0.0 < builder.V_CHAMFER < plain_volume
    assert builder.V_PIN == pytest.approx(plain_volume - builder.V_CHAMFER)


def test_stock_diameter_reference_carries_no_narration_callout() -> None:
    # Rule 4 / rule 7: the uncut stock diameter prints as bare (Ø 5/32) REF
    # without assembly usage narration beneath it; the general note already
    # states DIAMETER AS SUPPLIED and MHA-DT-00 owns the bonded installation.
    assert not hasattr(pin_spec, "PIN_DIA_CALLOUT")
    source = Path(drawing.__file__).read_text(encoding="utf-8")
    assert "swDoublePrimeMark" in source
    tree = ast.parse(source)
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "supplier_reference_dimension"
    ]
    assert len(calls) == 1
    callout_kw = next((kw for kw in calls[0].keywords if kw.arg == "callout"), None)
    assert callout_kw is None
    assert "BONDED IN HOLE" not in source
    dia_x, dia_y = drawing.RIGHT_KEEP["PinDia"]
    assert dia_x < drawing.RIGHT_CENTER[0] - 0.020
    assert dia_y > drawing.RIGHT_CENTER[1] + drawing.HALF_DIA + 0.010


def test_assembly_places_pin_axially_at_six_oclock() -> None:
    import build_dt_drive_train_assembly as assembly

    assert assembly.CRANK_HUB_PIN_ORIGIN == pytest.approx(
        (
            assembly.X_CRANK,
            assembly.Y_CRANK - geometry.AXIAL_PIN_RADIUS_FROM_AXIS,
            assembly.CRANK_FACE_Z,
        )
    )
    assert assembly.CRANK_HUB_PIN_ROWS[2] == pytest.approx((0.0, 0.0, 1.0))

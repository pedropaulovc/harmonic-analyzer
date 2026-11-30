"""Offline contracts for the pen hanger alignment pin (MHA-PN-08) drawing."""

from __future__ import annotations

from pathlib import Path

import pytest

import _config
import build_pn_pen_hanger_pin as pin
import draw_pn_pen_hanger_pin as drawing
import pn_pen_hanger_pin_spec as spec
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _printed_tolerance import drilled_oversize_mm, printed_band_mm


def test_required_drawing_paths_and_registry_row() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pn-pen-hanger-pin.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pn-pen-hanger-pin.pdf")
    assert (
        DRAWINGS_BY_NAME["pn_pen_hanger_pin"].script == Path(drawing.__file__).resolve()
    )
    assert "draw_pn_pen_hanger_pin.py" in PRECISION_MIGRATED_DRAWINGS
    row = _config.parts("pn-pen-hanger-pin")
    assert row["number"] == "MHA-PN-08"
    assert row["material"] == row["material_specification"]
    assert "1/16" in row["material_specification"]
    assert int(row["quantity"]) == 2


def test_pin_engages_both_bar_and_strap_over_1_5d_and_clears_fits() -> None:
    in_mm = 25.4
    assert spec.PIN_DIA == pytest.approx(in_mm / 16.0)
    assert spec.PIN_DIA_BAND == pytest.approx((0.0005 * in_mm, -0.0005 * in_mm))
    pin_max = spec.PIN_DIA + spec.PIN_DIA_BAND[0]
    pin_min = spec.PIN_DIA + spec.PIN_DIA_BAND[1]
    drill_plus = drilled_oversize_mm(unit="in")
    # Bonded in MHA-MG-08's 1/16 drilled blind hole: max gap stays inside
    # Loctite 638's 0.25 mm diametral limit.
    bar_hole_max = spec.PIN_DIA + drill_plus
    assert bar_hole_max - pin_min <= 0.25
    # Slip fit in MHA-PN-02's #52 (.0635) drilled thru hole for every rod in
    # the +/-.0005 band.
    strap_hole_min = 0.0635 * in_mm
    assert strap_hole_min > pin_max
    # Engagement >= 1.5D in both MHA-MG-08 (.25 +/-.01) and MHA-PN-02 at worst.
    xx_band = printed_band_mm(2, unit="in")
    assert spec.BAR_EMBED_DEPTH - xx_band >= 1.5 * spec.PIN_DIA
    assert (spec.PIN_LEN - xx_band) - (spec.BAR_EMBED_DEPTH + xx_band) >= 1.5 * spec.PIN_DIA


def test_marked_set_and_places_come_from_the_spec() -> None:
    assert pin.DRAWING_DIMENSIONS is spec.DRAWING_DIMENSIONS
    assert set(drawing.FRONT_KEEP) == set().union(*spec.DRAWING_DIMENSIONS.values())
    assert model_toleranced_dimensions(pin) == {}
    assert drawing.DIMENSION_CALLOUTS["PinDia"] is spec.PIN_DIA_CALLOUT
    assert drawing.DIMENSION_CALLOUTS["PinLen"] is spec.PIN_LEN_CALLOUT
    assert 'set_reference_dimensions(adapter, annotations, ("PinDia",))' in (
        Path(drawing.__file__).read_text(encoding="utf-8")
    )
    assert spec.DRAWING_PRECISION_BY_NAME == {"PinDia": 4, "PinLen": 2}
    assert not hasattr(spec, "DRAWING_NOTES")
    assert not hasattr(drawing, "RIGHT_KEEP")
    assert drawing.FRONT_KEEP["PinDia"][1] > drawing.FRONT_CENTER[1] + drawing.HALF_DIA
    assert drawing.FRONT_KEEP["PinLen"][1] < drawing.FRONT_CENTER[1] - drawing.HALF_DIA


def test_feature_export_manifest_covers_pin_faces() -> None:
    import export_features
    from _gtol_face import FaceGeometry

    manifest = export_features.requirement_manifest("pn_pen_hanger_pin")
    assert {k: v["kind"] for k, v in manifest["features"].items()} == {
        "datum_end": "face",
        "far_end": "face",
        "outer": "diameter",
    }
    selectors = export_features.feature_selectors("pn_pen_hanger_pin")
    half = spec.PIN_LEN / 2000.0
    r = spec.PIN_DIA / 2000.0
    faces = {
        "datum_end": FaceGeometry(None, 4001, (-1.0, 0.0, 0.0, -half, 0.0, 0.0), (-1.0, 0.0, 0.0), ()),
        "far_end": FaceGeometry(None, 4001, (1.0, 0.0, 0.0, half, 0.0, 0.0), (1.0, 0.0, 0.0), ()),
        "outer": FaceGeometry(None, 4002, (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, r), None, (-half, -r, -r, half, r, r)),
    }
    for name, face in faces.items():
        owners = [k for k, specs in selectors.items() if any(s.matches(face) for s in specs)]
        assert owners == [name], (name, owners)

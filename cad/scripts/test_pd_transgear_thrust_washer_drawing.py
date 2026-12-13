"""Offline contracts for the transgear thrust washer (MHA-PD-30) and its drawing."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

import _config
import _part_properties
import build_pd_transgear_thrust_washer as part
import draw_pd_transgear_thrust_washer as drawing
import pd_transgear_front_nut_spec as nut
import pd_transgear_pin_spec as pin
import pd_transgear_thrust_washer_spec as spec
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _inch_wall_limits import WALL_TARGET_MM
from _surface_finish import MACHINED_UM


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-thrust-washer.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-thrust-washer.pdf")
    assert drawing.PNG.as_posix().endswith("/png/pd-transgear-thrust-washer_drawing.png")
    row = DRAWINGS_BY_NAME["pd_transgear_thrust_washer"]
    assert row.script == Path(drawing.__file__).resolve()
    assert row.layout is DrawingLayout.LANDSCAPE
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_has_one_view() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.END_KEEP) | set(drawing.PROFILE_KEEP) == marked
    assert not set(drawing.END_KEEP) & set(drawing.PROFILE_KEEP)


def test_no_dimension_carries_a_model_band() -> None:
    assert model_toleranced_dimensions(part) == {}


def test_volume_budget() -> None:
    r = spec.OD / 2.0
    assert part.V_TOTAL == pytest.approx(
        math.pi * (r * r - (spec.BORE_DIA / 2.0) ** 2) * spec.THICKNESS
    )


def test_the_drilled_bore_passes_the_pin_and_the_wall_holds_its_target() -> None:
    assert (spec.BORE_SPEC.kind, spec.BORE_SPEC.size) == ("drilled_number", "#30")
    assert spec.ID_MIN > pin.DIA
    assert spec.WALL_WORST >= WALL_TARGET_MM
    assert spec.OD == nut.OD


def test_both_faces_run_machined_and_name_their_mates() -> None:
    faces = {control.key: control for control in spec.SURFACE_FINISHES}
    assert set(faces) == set(drawing.FACE_FINISHES) == {"nose_face", "nut_face"}
    assert {control.roughness_um for control in faces.values()} == {MACHINED_UM}

    def names(text: str, number: str) -> bool:
        return re.search(rf"(?<![\w-]){re.escape(number)}(?![\w-])", text) is not None

    assert names(faces["nose_face"].production_method, spec.SLEEVE_NUMBER)
    assert names(faces["nut_face"].production_method, nut.NUMBER)


def test_face_symbols_attach_to_their_own_end_of_the_profile() -> None:
    scale = drawing.SHEET_SCALE[0] / drawing.SHEET_SCALE[1] / 1000.0

    def sheet_x(z_mm: float) -> float:
        return drawing.PROFILE_CENTER[0] - (z_mm - spec.THICKNESS / 2.0) * scale

    faces = {control.key: control.face for control in spec.SURFACE_FINISHES}
    for key, (pick, _symbol) in drawing.FACE_FINISHES.items():
        assert pick[0] == pytest.approx(sheet_x(faces[key].offset_mm))
        radius = abs(pick[1] - drawing.PROFILE_CENTER[1]) / scale
        assert spec.BORE_DIA / 2.0 < radius < spec.OD / 2.0


def test_registry_row_is_the_turned_steel_mha_pd_30() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == "MHA-PD-30"
    assert int(row["quantity"]) == 1
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"
    material_title = _part_properties.material_title_for_row(row)
    assert material_title == "Low-carbon steel (1018 or 12L14)"
    assert len(material_title) <= _part_properties.TITLE_MATERIAL_MAX_CHARS
    assert "1018" in material_title and "12L14" in material_title
    assert "1018" in row["material_specification"]
    assert "12L14" in row["material_specification"]


def test_thickness_prints_xx_and_the_drill_its_exact_decimal() -> None:
    """The thickness is in no air stack (the nut is set on a feeler past it),
    so it takes the title block's .XX; the #30 prints .1285 (rule 3)."""
    assert spec.DRAWING_PRECISION_BY_NAME["WasherThickness"] == 2
    assert drawing.BORE_CALLOUT_PRECISION == {"hw-diam": spec.BORE_PLACES}
    assert f"{spec.BORE_DIA / 25.4:.{spec.BORE_PLACES}f}" == "0.1285"
    assert nut.ENGAGEMENT_D >= nut.ENGAGEMENT_FLOOR_D
    assert nut.TIP_PROUD_MIN >= 0.0


def test_the_part_off_target_is_the_thickness_plus_its_filing_allowance() -> None:
    """The traveler prints the part-off as one DRO position (traveler review
    r3): the washer's thickness plus the allowance the bench files off."""
    import tomllib

    params = tomllib.loads(
        (
            Path(__file__).resolve().parents[1]
            / "process"
            / "pd_transgear_thrust_washer"
            / "plan.toml"
        ).read_text(encoding="utf-8")
    )["parameters"]
    assert params["part_off_dro_in"] == pytest.approx(
        spec.THICKNESS / 25.4 + params["length_allowance_in"], abs=1e-6
    )

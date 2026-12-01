"""Offline contracts for the magnifying-wheel drum (MHA-MG-10) drawing."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import _config
import build_mg_wheel_drum as part
import draw_mg_wheel_drum as drawing
import mg_magnifying_wheel_geom as wheel_geom
import mg_wheel_drum_geom
import mg_wheel_drum_spec as spec
from _drawing_contract import model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/mg-wheel-drum.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/mg-wheel-drum.pdf")
    assert DRAWINGS_BY_NAME["mg_wheel_drum"].script == Path(drawing.__file__).resolve()


def test_every_turned_size_prints_on_the_section() -> None:
    # drawing-guidelines.md rule 11: the diameters on the side view, here
    # section A-A, from the half-section sketch it cuts.
    assert spec.DRAWING_DIMENSIONS["DrumProfile"] == {"DrumOd", "DrumBore", "DrumLen"}
    assert not hasattr(drawing, "FRONT_KEEP")


def test_every_marked_dimension_has_one_view_and_model_places() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.SECTION_KEEP) == marked
    assert set(drawing.DIMENSION_CALLOUTS) <= marked
    assert {
        (feature, name)
        for feature, names in spec.DRAWING_PRECISION.items()
        for name in names
    } == {
        (feature, name)
        for feature, names in spec.DRAWING_DIMENSIONS.items()
        for name in names
    }
    assert drawing.DRAWING_PRECISION_BY_NAME == {
        name: digits
        for names in spec.DRAWING_PRECISION.values()
        for name, digits in names.items()
    }


def test_every_size_carries_its_band_on_the_model() -> None:
    # The O.D. and the length have no fit band: they take the title block's
    # .XX and .XXX rows; the 1/2 drilled bore takes the DRILLED HOLES row
    # (owner ruling 2026-11-24, fit audit question 17).
    assert model_toleranced_dimensions(part) == {}
    # drawing-guidelines.md rule 17 (walls and webs) at the worst printed
    # corner: the O.D. printed .77 -.01 over the 1/2 drill's .504.
    assert mg_wheel_drum_geom.DRUM_BORE_BAND == pytest.approx((0.004 * 25.4, 0.0))
    assert mg_wheel_drum_geom.WALL_WORST == pytest.approx((0.76 - 0.504) * 25.4 / 2.0)
    assert mg_wheel_drum_geom.WALL_WORST >= mg_wheel_drum_geom.MIN_WALL


def test_drum_bonds_on_the_wheel_spigot_never_proud() -> None:
    # Drilled bore, made first; the spigot is turned to slide in it with the
    # bond's clearance, inside LOCTITE 638's gap.
    assert spec.DRUM_BORE == pytest.approx(0.500 * 25.4)
    assert spec.DRUM_BORE_DRILL == "1/2"
    assert spec.DRUM_BORE == wheel_geom.SPIGOT_DIA
    assert wheel_geom.DRUM_BOND_CLEARANCE == pytest.approx(
        (0.0005 * 25.4, 0.0025 * 25.4)
    )
    assert wheel_geom.DRUM_BOND_CLEARANCE[1] <= wheel_geom.LOCTITE_638_GAP_MAX
    assert wheel_geom.SPIGOT_DIA_MIN == pytest.approx(0.4975 * 25.4)
    assert drawing.DIMENSION_CALLOUTS["DrumBore"] == (
        "1/2 DRILL THRU\nMHA-MG-05 SPIGOT IS TURNED TO THIS BORE"
    )
    # Both lengths on the title block's .XXX row, each model inside its
    # printed limits: the longest drum still keeps its face under the
    # shortest spigot's, so it is never proud.
    assert spec.DRUM_LEN < wheel_geom.SPIGOT_LEN
    assert wheel_geom.DRUM_RECESS == pytest.approx((0.0, 0.020 * 25.4))
    assert (
        part.V_RING
        == math.pi
        * ((spec.DRUM_OD / 2.0) ** 2 - (spec.DRUM_BORE / 2.0) ** 2)
        * spec.DRUM_LEN
    )


def test_bore_mouths_clear_the_spigot_root() -> None:
    # Owner audit 2026-11-29 (inside-corner seats): both mouths .005-.010
    # x 45, the title block's .010 chamfer the printed maximum (ruling Q10,
    # auto-selected after timeout 2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent, owner review #2144); the least
    # leg covers the wheel spigot's R.004 MAX root with the drum hard on the
    # boss (gap 0).  The model is cut at the minimum (swTolLIMIT, lower
    # deviation zero).
    assert spec.DRUM_BORE_CHAMFER_LIMITS == pytest.approx((0.005 * 25.4, 0.010 * 25.4))
    assert spec.DRUM_BORE_CHAMFER == spec.DRUM_BORE_CHAMFER_LIMITS[0]
    assert wheel_geom.SPIGOT_ROOT_R_MAX == pytest.approx(0.004 * 25.4)
    assert (
        spec.DRUM_BORE_CHAMFER_LIMITS[0] + wheel_geom.DRUM_SEAT_CONTACT_GAP
        - wheel_geom.SPIGOT_ROOT_R_MAX
        == pytest.approx(wheel_geom.DRUM_SEAT_MARGIN)
    )
    # The margin is the .001 in the shop reads a size to, no less.
    assert wheel_geom.DRUM_SEAT_MARGIN >= 0.001 * 25.4 - 1e-9
    assert wheel_geom.DRUM_SEAT_LAND_MIN >= 0.001 * 25.4
    assert spec.DRAWING_DIMENSIONS["BoreChamfer"] == {"BoreChamferSize"}
    assert "BoreChamferSize" in drawing.SECTION_KEEP
    assert drawing.DIMENSION_CALLOUTS["BoreChamferSize"].startswith("X 45° BOTH ENDS")
    c, r_b = spec.DRUM_BORE_CHAMFER, spec.DRUM_BORE / 2.0
    assert part.V_CHAMFERS == pytest.approx(2.0 * math.pi * c**2 / 2.0 * (r_b + c / 3.0) * 2.0)


def test_registry_row() -> None:
    row = _config.parts("mg-wheel-drum")
    assert row["number"] == "MHA-MG-10"
    assert int(row["quantity"]) == 1
    assert "C36000" in str(row["material_specification"])
    assert part.MATERIAL == "Brass"


def test_bonded_bore_carries_no_finish_and_no_gdt() -> None:
    # drawing-guidelines.md rule 6: a bonded bore neither runs nor slides.
    assert spec.SURFACE_FINISHES == ()

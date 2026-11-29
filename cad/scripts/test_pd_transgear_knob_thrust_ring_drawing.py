"""Offline contracts for the transgear knob thrust ring (MHA-PD-15) drawing."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import pytest

import _config
import _printed_tolerance
import build_pd_transgear_knob_thrust_ring as part
import draw_pd_transgear_knob_thrust_ring as drawing
import pd_transgear_knob_thrust_ring_spec as spec
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN, STACK_NAME


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith(
        "/slddrw/pd-transgear-knob-thrust-ring.SLDDRW"
    )
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-knob-thrust-ring.pdf")
    assert (
        DRAWINGS_BY_NAME["pd_transgear_knob_thrust_ring"].script
        == Path(drawing.__file__).resolve()
    )
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_has_one_view_and_model_places() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    # One revolve's profile in section A-A's cutting plane: every dimension
    # prints on the section, none on the face view.
    assert set(drawing.SIDE_KEEP) == marked
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked
    assert {
        (feature, name)
        for feature, names in spec.DRAWING_PRECISION.items()
        for name in names
    } == {
        (feature, name)
        for feature, names in spec.DRAWING_DIMENSIONS.items()
        for name in names
    }
    # The bore's process and the length's stack callout ride their own
    # dimensions on the section; each rides a dimension its feature marks.
    for feature, callouts in spec.DIMENSION_CALLOUTS.items():
        assert set(callouts) <= spec.DRAWING_DIMENSIONS[feature], feature
        assert set(callouts) <= set(drawing.SIDE_KEEP), feature


def test_the_float_stop_carries_its_band_and_the_bore_takes_the_drilled_row() -> None:
    """The length is the forward stop of the knob's end float (contract §12):
    its band lives on the model dimension, from a named constant.  The bore
    (drilled, never under size) and the O.D. carry no band of their own: the
    DRILL THRU callout takes the title block's DRILLED HOLES row and the O.D.
    is governed by its places alone."""
    assert model_toleranced_dimensions(part) == {
        ("RingProfile", "RingLength"): "LENGTH_TOL",
    }
    assert spec.ID_BAND == (_printed_tolerance.drilled_oversize_mm(unit=spec.UNIT), 0.0)


def test_the_banded_length_names_the_stack_it_serves() -> None:
    """drawing-guidelines.md rule 4: a band tighter than the title block names
    the mating parts it serves, by drawing number."""
    shaft = _config.parts("pd-transgear-knob-shaft")["number"]
    bush = _config.parts("pd-transgear-knob-bush")["number"]
    assert spec.LENGTH_TOL < _printed_tolerance.printed_band_mm(
        spec.LENGTH_PLACES, unit=spec.UNIT
    )
    assert spec.DIMENSION_CALLOUTS["RingProfile"]["RingLength"] == spec.LENGTH_CALLOUT
    assert shaft in spec.LENGTH_CALLOUT and bush in spec.LENGTH_CALLOUT
    assert _config.parts("pd-transgear-arm-plate")["number"] not in spec.LENGTH_CALLOUT
    assert STACK_NAME in spec.LENGTH_CALLOUT


def test_the_drawing_reads_the_callouts_back_and_never_writes_them() -> None:
    """Text set from the drawing writes through to the built part (#1942): the
    part build authors every callout and the sheet only reads it back."""
    source = Path(drawing.__file__).read_text(encoding="utf-8")
    assert "SetText(" not in source
    assert "set_dimension_callouts" not in source
    assert "set_reference_dimensions" not in source
    assert "_author_dimension_callouts(adapter)" in Path(part.__file__).read_text(
        encoding="utf-8"
    )


def test_the_length_text_stands_clear_of_its_extension_lines() -> None:
    """The span between the faces is too short for the banded text; it stands
    right of the rear face's extension line, above the O.D.'s."""
    x, y = drawing.SIDE_KEEP["RingLength"]
    assert x > drawing._sheet_x(spec.LENGTH) + 0.025
    assert y > drawing.SIDE_CENTER[1] + spec.OD * drawing._S / 2000.0 + 0.020


def test_ring_bore_and_opposed_axial_faces_consume_the_new_interface() -> None:
    # Owner ruling 2026-11-20 (Pedro), #2425: the ring's O.D. is the bush
    # hub's, read from the bush geometry rather than retyped.
    import pd_transgear_knob_bush_geometry as bush

    assert spec.OD == bush.HUB_DIA == pytest.approx(13.208)  # .52
    assert spec.OD_PLACES == bush.HUB_DIA_PLACES
    assert spec.ID == pytest.approx(6.5278)  # .257
    assert spec.ID_BAND == pytest.approx((0.1016, 0.0))
    assert spec.LENGTH == pytest.approx(6.7818)  # .267, the 3/8 arm (#2019)
    assert spec.LENGTH_TOL == pytest.approx(FIT_LENGTH_BAND_IN)
    assert part.V_RING == pytest.approx(
        math.pi * ((spec.OD / 2.0) ** 2 - (spec.ID / 2.0) ** 2) * spec.LENGTH
    )
    assert spec.DIMENSION_CALLOUTS["RingProfile"]["BoreDia"] == spec.BORE_CALLOUT
    assert "DRILL" in spec.BORE_CALLOUT and "REAM" not in spec.BORE_CALLOUT
    # Owner audit 2026-11-29 (inside-corner seats): both mouths chamfered
    # at least the MHA-PD-08 journal root's R.004 MAX, capped by the title
    # block's break; the model cuts the least.
    # The leg prints on the chamfer feature's own dimension in section A-A,
    # its rows under it (Codjiflo r1 on #3838: no constant typed into text).
    assert spec.BORE_CALLOUT == "DRILL THRU"
    assert spec.DRAWING_DIMENSIONS["BoreMouths"] == {"BoreMouthChamfer"}
    assert spec.DRAWING_PRECISION["BoreMouths"] == {"BoreMouthChamfer": 3}
    assert spec.DIMENSION_CALLOUTS["BoreMouths"] == {
        "BoreMouthChamfer": "MIN X 45\u00b0\nBOTH ENDS"
    }
    assert "BoreMouthChamfer" in drawing.SIDE_KEEP
    assert spec.BORE_MOUTH_CHAMFER_LIMITS == pytest.approx((0.006 * 25.4, 0.010 * 25.4))
    c = spec.BORE_MOUTH_CHAMFER
    assert part.V_MOUTHS == pytest.approx(
        2.0 * math.pi * c * c * (spec.ID / 2.0 + c / 3.0)
    )
    assert drawing._sheet_x(spec.LENGTH) - drawing._sheet_x(0.0) == pytest.approx(
        spec.LENGTH * drawing._S / 1000.0
    )


def test_wall_holds_at_the_worst_case_the_sheet_prints() -> None:
    """drawing-guidelines.md rule 17 (walls and webs): the smallest O.D. its printed row accepts over the
    largest bore its band accepts."""
    od_band = _printed_tolerance.printed_band_mm(spec.OD_PLACES, unit=spec.UNIT)
    worst = ((spec.OD - od_band) - (spec.ID + max(spec.ID_BAND))) / 2.0
    assert worst >= spec.WALL_FLOOR
    assert spec.WALL_WORST == pytest.approx(worst, abs=0.01)
    # (.51 - .261) / 2 = .1245 at the .52 hub O.D.
    assert spec.WALL_WORST == pytest.approx(0.1245 * 25.4, abs=1e-9)


def _ring_spec_fresh():
    fresh_spec = importlib.util.spec_from_file_location(
        "_ring_perturbed", spec.__file__
    )
    fresh = importlib.util.module_from_spec(fresh_spec)
    fresh_spec.loader.exec_module(fresh)
    return fresh


def test_the_wall_gate_refuses_a_coarser_printed_row(monkeypatch) -> None:
    # Positive control: the title block as it is.
    assert _ring_spec_fresh().WALL_WORST == pytest.approx(spec.WALL_WORST)
    # Negative control: an O.D. row loose enough to thin the wall under 2.0.
    monkeypatch.setattr(
        _printed_tolerance, "printed_deviations", lambda _value, _places, **_: (-4.0, 4.0)
    )
    with pytest.raises(AssertionError, match="floor"):
        _ring_spec_fresh()


def test_the_od_prints_at_the_coarsest_row_its_wall_allows() -> None:
    """drawing-guidelines.md rule 17 (walls and webs): nothing fits on the O.D., so it prints at the
    inch title block's loosest .XX row once the wall holds there."""
    assert spec.worst_wall(2) >= spec.WALL_FLOOR
    assert spec.OD_PLACES == 2


def test_the_diameters_are_dimensioned_on_the_section_either_side() -> None:
    """drawing-guidelines.md rule 11 (turned parts read like the lathe): both
    diameters sit on the section, the O.D. left of the front face (with the
    mouths' leg and the front finish inside its witness band) and the bore
    right of the rear face, so no two dimension lines share a side."""
    half_od = spec.OD * drawing._S / 2000.0
    half_id = spec.ID * drawing._S / 2000.0
    front_x = drawing._sheet_x(0.0)
    rear_x = drawing._sheet_x(spec.LENGTH)
    od_x, od_y = drawing.SIDE_KEEP["RingOd"]
    bore_x, bore_y = drawing.SIDE_KEEP["BoreDia"]
    leg_x, leg_y = drawing.SIDE_KEEP["BoreMouthChamfer"]
    assert od_y == bore_y == drawing.SIDE_CENTER[1]
    assert od_x < leg_x - 0.015 and leg_x < front_x - 0.015
    assert bore_x > rear_x + 0.020
    # The O.D.'s text ("Ø.52") stands clear of the face view's centre mark.
    end_right = drawing.END_CENTER[0] + half_od + 0.005
    assert od_x - 0.006 > end_right + 0.010
    # The leg's three rows sit inside the O.D.'s witness band.
    assert drawing.SIDE_CENTER[1] < leg_y < drawing.SIDE_CENTER[1] + half_od - 0.010
    # The front face's finish symbol stands between the part and the O.D.'s
    # dimension line, inside its witness band, under the leg's rows.
    (pick_x, _pick_y), (symbol_x, symbol_y) = drawing.FACE_FINISHES["front_face"]
    assert pick_x == pytest.approx(front_x)
    assert od_x + 0.010 < symbol_x < front_x
    assert abs(symbol_y - drawing.SIDE_CENTER[1]) < half_od
    # The rear face's symbol stands below the part, under the bore's lower
    # witness and over the section's caption.
    (pick_x, _pick_y), (symbol_x, symbol_y) = drawing.FACE_FINISHES["rear_face"]
    assert pick_x == pytest.approx(rear_x)
    assert symbol_y < drawing.SIDE_CENTER[1] - half_id - 0.015
    assert symbol_y > drawing.SECTION_CAPTION_XY[1] + 0.008
    # The length dimension stays above the part, clear of the O.D.
    assert drawing.SIDE_KEEP["RingLength"][1] > drawing.SIDE_CENTER[1] + half_od


def test_registry_row_is_the_turned_brass_mha_156() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == "MHA-PD-15"
    assert int(row["quantity"]) == 1
    assert "C36000" in row["material_specification"]
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"

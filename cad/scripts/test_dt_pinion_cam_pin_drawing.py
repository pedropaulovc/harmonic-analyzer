"""Offline contracts for the pinion cam-follower-pin drawing."""

from __future__ import annotations

from pathlib import Path

import pytest

import dt_pinion_cam_pin_spec
import draw_dt_pinion_cam_pin as drawing
import build_dt_pinion_cam_pin as pin
from _drawing_contract import model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-pinion-cam-pin.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-pinion-cam-pin.pdf")
    assert drawing.PNG.as_posix().endswith("/png/dt-pinion-cam-pin_drawing.png")
    assert DRAWINGS_BY_NAME["dt_pinion_cam_pin"].script == Path(drawing.__file__).resolve()


def test_spec_is_the_single_source_of_the_marked_dimension_set() -> None:
    assert pin.DRAWING_DIMENSIONS is dt_pinion_cam_pin_spec.DRAWING_DIMENSIONS
    marked = set().union(*dt_pinion_cam_pin_spec.DRAWING_DIMENSIONS.values())
    kept = set(drawing.RIGHT_KEEP)
    assert kept == marked
    assert set(drawing.DIMENSION_CALLOUTS) <= kept
    assert drawing.PIN_DIA == dt_pinion_cam_pin_spec.PIN_DIA
    assert drawing.PIN_DIA == pytest.approx(0.1563 * 25.4)  # 5/32 drill rod
    assert drawing.PIN_LEN == dt_pinion_cam_pin_spec.PIN_LEN


def test_sheet_runs_at_8_to_1_with_a_4_to_1_pictorial() -> None:
    # Fable review r4: at 4:1 the pin was tiny and bunched in the top half.
    assert drawing.SHEET_SCALE == (8.0, 1.0)
    assert dt_pinion_cam_pin_spec.ISOMETRIC_VIEW_NOTE == "ISOMETRIC VIEW SCALE 4:1"


def test_side_view_lies_as_turned_with_the_end_view_in_projection() -> None:
    """Machinist review of 7f7fc1717: the end view sat beside a vertical
    elevation, out of projection, carrying the only diameter.  The side view
    now lies horizontal (drawing-guidelines.md rule 11 (turned parts read like the lathe), turned parts), the end view projects to its
    left on the same Y station (third angle), and the Ø prints on the side
    view beside the length."""
    assert drawing.FRONT_CENTER[1] == drawing.RIGHT_CENTER[1]
    crown_apex_x = drawing.side_view_x(drawing.OVERALL)
    seated_end_x = drawing.side_view_x(0.0)
    assert seated_end_x - crown_apex_x == pytest.approx(drawing.OVERALL * drawing._S)
    end_view_right = drawing.FRONT_CENTER[0] + drawing.HALF_DIA
    assert end_view_right + 0.050 < crown_apex_x
    assert seated_end_x < 0.325  # clear of the isometric's note column
    assert drawing.ISO_NOTE_XY[0] > seated_end_x + 0.015
    top = drawing.RIGHT_CENTER[1] + drawing.HALF_DIA
    bottom = drawing.RIGHT_CENTER[1] - drawing.HALF_DIA
    # The overall sits above the view, the diameter below, the crown radius
    # leader at the lower left of the crown.
    assert top < drawing.RIGHT_KEEP["Overall"][1] < 0.255
    assert 0.080 < drawing.RIGHT_KEEP["PinDia"][1] < bottom
    assert drawing.RIGHT_KEEP["PinDia"][0] > drawing.RIGHT_CENTER[0]
    x, y = drawing.RIGHT_KEEP["CapR"]
    assert end_view_right < x < crown_apex_x
    assert 0.080 < y < drawing.RIGHT_CENTER[1]


def test_sheet_has_no_general_notes() -> None:
    """Machinist review r1 of #1009: the sharp-crown-root note argued with the
    title block and named no reason; the crown root takes the title block's
    edge break like every other edge, and the bond is the fit-up step."""
    assert not hasattr(dt_pinion_cam_pin_spec, "DRAWING_NOTES")


def test_bonded_slip_fit_replaces_the_press() -> None:
    """U27 (Main, 2026-09-23): stock drill rod slipped into the strap's seat
    and bonded with LOCTITE 638 (the U6 drum-to-arbor precedent).  #290: 5/32
    drill rod (+/-.0005) in the .157 +.003/.000 end-milled seat (owner ruling
    2026-11-23, tool audit Q8)."""
    import dt_pinion_bracket_spec

    assert dt_pinion_cam_pin_spec.PIN_DIA == pytest.approx(0.1563 * 25.4)
    assert dt_pinion_cam_pin_spec.PIN_DIA_BAND == (0.0127, -0.0127)
    assert dt_pinion_cam_pin_spec.SEAT_BAND == dt_pinion_bracket_spec.PIN_SEAT_DIA_BAND
    seat_min = dt_pinion_bracket_spec.PIN_BORE + dt_pinion_bracket_spec.PIN_SEAT_DIA_BAND[1]
    seat_max = dt_pinion_bracket_spec.PIN_BORE + dt_pinion_bracket_spec.PIN_SEAT_DIA_BAND[0]
    pin_min = dt_pinion_cam_pin_spec.PIN_DIA + dt_pinion_cam_pin_spec.PIN_DIA_BAND[1]
    pin_max = dt_pinion_cam_pin_spec.PIN_DIA + dt_pinion_cam_pin_spec.PIN_DIA_BAND[0]
    assert round(seat_min - pin_max, 6) == 0.00508
    assert round(seat_max - pin_min, 6) == 0.10668
    assert seat_max - pin_min <= dt_pinion_cam_pin_spec.RETAINING_COMPOUND_MAX_GAP_MM
    # drawing-guidelines.md rule 7 (notes: few, flagged, never a method) (Main's MHA-DT-25 eye pass): the bond is the fit-up step, not a note.
    assert dt_pinion_cam_pin_spec.ASSEMBLY_STEP == (
        "BOND 2X MHA-DT-25, ONE INTO EACH MHA-DT-14 FOLLOWER SEAT WITH LOCTITE 638."
    )
    assert "MHA-DT-14" in drawing.DIMENSION_CALLOUTS["PinDia"]
    # Rule 4: the standard fit name with its LOCTITE grade.
    assert "BONDED FIT IN" in drawing.DIMENSION_CALLOUTS["PinDia"]
    assert "LOCTITE 638" in drawing.DIMENSION_CALLOUTS["PinDia"]
    assert "SLIP FIT" not in drawing.DIMENSION_CALLOUTS["PinDia"]
    import draw_dt_pinion_bracket

    # #3693: the seat callout flags note 1, which names the mate.
    assert "SEE NOTE 1" in draw_dt_pinion_bracket.DIMENSION_CALLOUTS["PinSeatDia"]
    assert "MHA-DT-25" in dt_pinion_bracket_spec.DRAWING_NOTES


def test_the_bond_step_counts_one_pin_per_strap() -> None:
    """final877 eye pass (A03 sheet 8, step 14): the step named no count, so a
    fitter could bond one follower pin and stop.  It prints the BOM quantity,
    and that quantity is one per strap."""
    import _config

    pins = _config.parts("dt-pinion-cam-pin")["quantity"]
    straps = _config.parts("dt-pinion-bracket")
    assert straps["number"] == dt_pinion_cam_pin_spec.SEAT_NUMBER
    assert pins == straps["quantity"] == 2
    step = dt_pinion_cam_pin_spec.ASSEMBLY_STEP
    assert step.startswith(f"BOND {pins}X MHA-DT-25, ONE INTO EACH MHA-DT-14 ")


def test_no_gdt_the_shank_carries_the_finish_and_nothing_is_banded() -> None:
    """drawing-simplicity-policy.md `GD&T allowlist (rule 5)`: a pin is not on
    the GD&T allowlist.  drawing-guidelines.md rule 6 (roughness symbols only
    where a surface runs, slides or locates): the cam rides the Ø4 shank, a
    cam-follower contact (Codex P2 on #1687); the crown touches nothing.
    Machinist review r1 of #1009: the length and crown radius bands named no
    mate; they take the title block's .XX.  Machinist review r1 (farm run
    20261124T110807008Z): the shank is bought to size, so it prints the stock
    and no band (rule 4)."""
    from _gtol_cylinder import CylinderFace

    assert not hasattr(dt_pinion_cam_pin_spec, "GEOMETRIC_TOLERANCES_MM")
    (control,) = dt_pinion_cam_pin_spec.SURFACE_FINISHES
    assert control.key == "shank"
    assert control.roughness_um == 1.6
    assert control.face == CylinderFace(diameter_mm=dt_pinion_cam_pin_spec.PIN_DIA)
    assert model_toleranced_dimensions(pin) == {}
    assert "FINAL SIZE" not in drawing.DIMENSION_CALLOUTS["PinDia"]
    # Rule 7: the length and the crown radius carry their values only.
    assert set(drawing.DIMENSION_CALLOUTS) == {"PinDia"}
    assert "CapR" in drawing.RIGHT_KEEP
    # The faced overall prints on its .XX grid ([dwg.spec.decimal-places]).
    assert drawing.OVERALL == pytest.approx(0.82 * 25.4, abs=1e-9)


def test_the_cam_rides_the_shank_short_of_the_crown() -> None:
    """The representative finish station lies on the exposed shank, not the
    crown.  Down/up axis projections are reachability landmarks, not the
    operating contact extent; an independent all-angle bound excludes crown."""
    import build_dt_drive_train_assembly as asm

    stations = []
    for centre, normal, ecc in (
        (asm._FPIN_C, asm._SPR_N, -asm.CAM_ECC),
        (asm._FPIN_C_ENG, asm._N_ENG, asm.CAM_ECC),
    ):
        axis = (asm.LIFT_X, asm.LIFT_Y + ecc)
        foot = -((axis[0] - centre[0]) * normal[0] + (axis[1] - centre[1]) * normal[1])
        stations.append(foot - asm._FPIN_S0)
    contact = drawing.CAM_CONTACT_FROM_SEATED_END_MM
    assert min(stations) - 0.5 < contact < max(stations) + 0.5
    assert dt_pinion_cam_pin_spec.SEAT_LEN < min(stations)
    assert max(stations) < dt_pinion_cam_pin_spec.PIN_LEN - 3.0
    # Independently exclude the crown over every nominal cam/strap angle:
    # projection on a unit pin axis cannot exceed the pivot-to-cam distance.
    # The seated root is _FPIN_S0 outboard of the pivot/strap centreline.
    from math import hypot

    furthest_contact = (
        hypot(asm.LIFT_X - asm.PIVOT_X, asm.LIFT_Y - asm.PIVOT_Y)
        + asm.CAM_ECC
        - asm._FPIN_S0
    )
    assert furthest_contact < dt_pinion_cam_pin_spec.PIN_LEN - 2.0


# The finish symbol's ink relative to its V root at 2.5 mm character height:
# the leader leaves the shelf's right end; the "Ra 1.6" text sits above the
# shelf, right of it (r5 layout audit: text 4.2-6.8 mm above the root), and
# the CAM CONTACT target prints a row above the bar, about 11.5 mm up.
_SHELF_LEFT_DX = -0.0030
_LEADER_ELBOW_DX = 0.00635
_SYMBOL_TOP_DY = 0.0115


def test_shank_finish_sits_clear_above_the_shank() -> None:
    x, y = drawing.SHANK_FINISH_SYMBOL_XY
    model_x, model_y, model_z = drawing._shank_point()
    target = (
        drawing.side_view_x(model_z * 1000.0),
        drawing.RIGHT_CENTER[1] + model_y * drawing.SHEET_SCALE[0],
    )
    assert model_x == 0.0
    assert dt_pinion_cam_pin_spec.SEAT_LEN < model_z * 1000.0 < drawing.PIN_LEN
    assert target[1] == pytest.approx(drawing.RIGHT_CENTER[1] + drawing.HALF_DIA)
    # The leader falls from the shelf end to the shank's upper edge, so it
    # passes below the text that sits above the shelf.
    assert y > target[1] + 0.004
    assert target[0] > x + _LEADER_ELBOW_DX + 0.005
    # Clear of the crown apex's extension line and under the overall.
    assert x + _SHELF_LEFT_DX > drawing.side_view_x(drawing.OVERALL) + 0.005
    # r5 layout audit: the length's dimension line runs 8 mm under its keep point.
    depth_line = drawing.RIGHT_KEEP["Overall"][1] - 0.008
    assert depth_line - (y + _SYMBOL_TOP_DY) > _SYMBOL_TOP_DY
    assert (
        dt_pinion_cam_pin_spec.SURFACE_FINISHES[0].production_method
        == dt_pinion_cam_pin_spec.SHANK_FINISH_TARGET
    )


def test_part_stamps_make_critical_drawing_properties() -> None:
    import _config

    spec = _config.parts("dt-pinion-cam-pin")
    assert spec["number"] == "MHA-DT-25"
    assert "5/32" in spec["material_specification"]
    assert spec["material_specification"]
    assert spec["finish"]
    assert "fit_class" not in spec
    assert int(spec["quantity"]) == 2


def test_pin_diameter_prints_the_stock_not_limits_of_size() -> None:
    """Rule 4: a diameter bought to size and never cut prints the stock, not
    limits of size (machinist review r1, farm run 20261124T110807008Z: the
    ±.0005 banded the bought 5/32 drill rod).  Fit audit F22 carries no owner
    ruling, so the stock form stands (drawing-guidelines rule 4, form 4's
    bought-to-size clause).  The size prints REF; the bonded fit keeps its words."""
    import _config

    row = _config.parts("dt-pinion-cam-pin")
    callout = drawing.DIMENSION_CALLOUTS["PinDia"]
    assert callout is dt_pinion_cam_pin_spec.PIN_DIA_CALLOUT
    assert callout == (
        "5/32 DRILL ROD, AS SUPPLIED; BONDED FIT IN\n"
        "MHA-DT-14 FOLLOWER SEAT, LOCTITE 638"
    )
    assert "5/32 in" in row["material"]
    assert "drill rod" in row["process"]
    assert "set_reference_dimensions(adapter, annotations, (\"PinDia\",))" in (
        Path(drawing.__file__).read_text(encoding="utf-8")
    )


def test_finish_states_the_condition_not_the_method() -> None:
    """Machinist review of 7f7fc1717: "crown turned" prescribed a method the
    crown's radius and roughness already define."""
    import _config

    finish = _config.parts("dt-pinion-cam-pin")["finish"]
    assert "turned" not in finish.lower()
    assert finish == "as-received drill rod; protect with ISO VG 32 machine-oil film"


def test_the_part_owns_the_printed_precision() -> None:
    """Codex P2 on #814: the sheet set PinDia's places itself.  The part now
    authors every marked dimension's places and the sheet only asserts them."""
    from _drawing_contract import (
        PRECISION_MIGRATED_DRAWINGS,
    )

    precision = dt_pinion_cam_pin_spec.DRAWING_PRECISION
    assert {
        feature: set(names) for feature, names in precision.items()
    } == dt_pinion_cam_pin_spec.DRAWING_DIMENSIONS
    assert dt_pinion_cam_pin_spec.DRAWING_PRECISION_BY_NAME == {
        "PinDia": 4,
        "Overall": 2,
        "CapR": 2,
    }
    assert "draw_dt_pinion_cam_pin.py" in PRECISION_MIGRATED_DRAWINGS

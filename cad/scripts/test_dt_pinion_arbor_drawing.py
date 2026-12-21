"""Behavioral release contracts for the integral MHA-DT-22 pinion arbor."""

from __future__ import annotations

import math
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import _sketch

import build_dt_pinion_arbor as part
import draw_dt_pinion_arbor as drawing
import dt_pinion_arbor_geometry as geometry
import dt_pinion_arbor_notes as sheet
import dt_pinion_arbor_spec as spec
import dt_pinion_handle_geometry as rod_geometry
import dt_pinion_handle_spec as crossrod
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import printed_band_mm


def test_required_drawing_paths_and_registry() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/dt-pinion-arbor.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/dt-pinion-arbor.pdf")
    assert drawing.PNG.as_posix().endswith("/png/dt-pinion-arbor_drawing.png")
    assert DRAWINGS_BY_NAME["dt_pinion_arbor"].script == Path(drawing.__file__).resolve()


def test_spec_is_the_single_source_of_every_printed_dimension() -> None:
    # The sheet's maps are the spec's plus the back bond land's and the collar
    # span's diameters (dt_pinion_arbor_notes); builder and drawing read the
    # same objects.
    assert part.DRAWING_DIMENSIONS is sheet.DRAWING_DIMENSIONS
    assert drawing.DRAWING_DIMENSIONS is sheet.DRAWING_DIMENSIONS
    assert part.DRAWING_PRECISION is sheet.DRAWING_PRECISION
    assert part.REFERENCE_SKETCHES is sheet.REFERENCE_SKETCHES
    added = {"BackBondReference": {"BackBondDia"}, "CollarSpanReference": {"CollarSpanDia"}}
    assert sheet.DRAWING_DIMENSIONS == {**spec.DRAWING_DIMENSIONS, **added}
    assert not set(added) & set(spec.DRAWING_DIMENSIONS)
    marked = set().union(*sheet.DRAWING_DIMENSIONS.values())
    kept = (
        set(drawing.DONOR_KEEP)
        | set(drawing.PRINCIPAL_KEEP)
        | set(drawing.DETAIL_KEEP)
    )
    # The drum station stays marked in the model but does not print: it is
    # MHA-DT-00's assembly setting (rule 7).
    assert drawing.UNPRINTED_DIMENSIONS == {"DrumStationFromHeadRear"}
    assert not kept & drawing.UNPRINTED_DIMENSIONS
    assert kept | drawing.UNPRINTED_DIMENSIONS == marked
    assert set(sheet.DRAWING_PRECISION_BY_NAME) == marked
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked - {
        "BackBondDia",
        "CollarSpanDia",
    }
    assert not hasattr(spec, "DRAWING_REFERENCE_PRECISION")
    # The donor carries the head diameter only; the neck's imports straight
    # into detail A.
    assert {"HeadDia"} == set(drawing.DONOR_KEEP)
    assert "NeckDia" in drawing.DETAIL_KEEP
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_integral_arbor_keeps_the_released_stations_around_a_longer_head() -> None:
    # drawing-guidelines.md rule 17 (walls and webs) (audit W6) grew the head 9.0 -> 10.5, and the machinist review of
    # 7f7fc1717 (Main's option 2) to 11.5, each time about the released
    # crossrod station; machinist review r5 of #1685 grew it forward only, to
    # 12.2.  #290 snapped the inch print: the rear face moved 0.09 aft so the
    # drum station prints 2.40, the head is .48 and the neck .41 long, and the
    # .23 crossrod station leaves the crossrod 0.002 forward of -6.5.
    assert spec.HEAD_CENTER_Z == pytest.approx(-6.502)
    assert spec.HEAD_LEN == pytest.approx(12.192)
    assert spec.HEAD_REAR_Z == pytest.approx(-0.66)
    assert spec.HEAD_REAR_Z == pytest.approx(spec.HEAD_CENTER_Z + spec.CROSS_HOLE_STATION)
    assert spec.HEAD_FRONT_Z == pytest.approx(spec.HEAD_REAR_Z - spec.HEAD_LEN)
    assert spec.NECK_END_Z == pytest.approx(9.754)
    # #4713: the back end is cut to fit, its dome root at the back MHA-DT-14's
    # outer face with the drum hard on that strap: drum station + drum + strap.
    assert spec.SHAFT_LEN == pytest.approx(223.368)
    assert spec.SHAFT_LEN == pytest.approx(
        spec.HEAD_REAR_Z + spec.DRUM_STATION + geometry.DRUM_LEN + geometry.STRAP_T
    )
    assert spec.BACK_RIM_FROM_HEAD_REAR == pytest.approx(8.82 * 25.4)
    assert spec.OVERALL_LEN == pytest.approx(
        spec.SHAFT_LEN + spec.BACK_CAP_SAG - (spec.HEAD_FRONT_Z - spec.HEAD_CAP_SAG)
    )
    assert spec.EXPOSED_SHAFT_LEN == pytest.approx(spec.SHAFT_LEN - spec.NECK_END_Z)
    assert spec.BACK_RIM_FROM_HEAD_REAR == pytest.approx(spec.SHAFT_LEN - spec.HEAD_REAR_Z)


def test_crossrod_hole_station_is_toleranced_with_a_rule_12_web() -> None:
    # Machinist review r3 of #1685 (clarity, 3 of 3 runs): CENTRED gave no
    # datum face and no band, so the hole prints an ordinary station from the
    # head rear face.  r5 (over-specification): no band is tightened to hold
    # the wall (rules 4 and 17); every band is the title-block row for the
    # places its value needs.  Both webs hold the .080 in target.
    assert spec.DRAWING_DIMENSIONS["CrossHoleStationReference"] == {
        "CrossHoleFromHeadRear"
    }
    assert spec.CROSS_HOLE_FROM_HEAD_REAR == pytest.approx(spec.CROSS_HOLE_STATION)
    assert spec.CROSS_HOLE_STATION == pytest.approx(5.842)  # .23
    assert spec.DRAWING_PRECISION_BY_NAME["CrossHoleFromHeadRear"] == 2
    assert spec.CROSS_HOLE_STATION_BAND == printed_band_mm(2, unit="in")
    assert spec.HEAD_LEN_BAND == printed_band_mm(2, unit="in")
    assert "CrossHoleFromHeadRear" not in drawing.DIMENSION_CALLOUTS
    assert "CrossHoleFromHeadRear" in drawing.DETAIL_KEEP
    assert "CENTRED" not in spec.CROSS_HOLE_CALLOUT
    hole_upper = (spec.CROSS_HOLE_DIA + spec.CROSS_HOLE_DIA_BAND[0]) / 2.0
    rear = spec.CROSS_HOLE_STATION - spec.CROSS_HOLE_STATION_BAND - hole_upper
    front = (
        (spec.HEAD_LEN - spec.HEAD_LEN_BAND)
        - (spec.CROSS_HOLE_STATION + spec.CROSS_HOLE_STATION_BAND)
        - hole_upper
    )
    assert spec.CROSS_HOLE_WEB_WORST == pytest.approx(min(rear, front))
    assert spec.CROSS_HOLE_WEB_TARGET == WALL_TARGET_MM
    assert spec.CROSS_HOLE_WEB_WORST >= spec.CROSS_HOLE_WEB_TARGET


def test_cross_hole_callout_does_not_name_the_crowned_head() -> None:
    """Machinist review of 7f7fc1717 (blocker): "CENTRED ON HEAD LENGTH" could
    mean the straight Ø15 cylinder or the whole crowned head.  Since r3 of
    #1685 the station is a dimension from the head rear face, and the
    callout names only the process and the mate."""
    assert "HEAD LENGTH" not in spec.CROSS_HOLE_CALLOUT
    assert "CYLINDER" not in spec.CROSS_HOLE_CALLOUT


def test_integral_head_owns_the_crossrod_interface() -> None:
    assert spec.HEAD_DIA == pytest.approx(14.986)  # .59
    assert spec.NECK_DIA == pytest.approx(10.414)  # .41
    assert spec.NECK_LEN == pytest.approx(spec.NECK_END_Z - spec.HEAD_REAR_Z)
    callout = drawing.DIMENSION_CALLOUTS["CrossHoleDia"]
    assert callout is drawing.CROSS_HOLE_CALLOUT
    # Fit audit F14 (drawing-guidelines rule 4, form 3, recommended form): the reamed
    # hole prints no band; the rod entering by hand is its acceptance and
    # the compound is named (rule 4 v2), in two rows (rule 7).  Rule 23: the
    # bond's diametral clearance prints too (machinist review r1, farm run
    # 20261124T110807008Z, blocker).
    assert callout == (
        "REAM THRU; MHA-DT-15 ROD ENTERS BY HAND;\n"
        "BOND LOCTITE 638, CLEARANCE .0010-.0035"
    )
    # Machinist review r1 of #1685 (blocker): the band names its mate, and
    # every mate a callout names is the registry's part number.
    import _config

    assert spec.CROSSROD_NUMBER == _config.parts("dt-pinion-handle")["number"]
    assert spec.STRAP_NUMBER == "MHA-DT-14"
    assert spec.DRUM_NUMBER == "MHA-DT-01"
    # Fable r-delta (Main ruling B): MHA-DT-15's bond and acceptance are
    # instructions for a part not on this print; MHA-DT-15 carries both.
    assert "MHA-DT-15" not in spec.DRAWING_NOTES
    assert "SHALL NOT TURN OR SLIDE BY HAND" in crossrod.ASSEMBLY_STEP


def test_crossrod_is_a_bonded_slip_fit_not_a_press() -> None:
    """R1 (U27 precedent): as-received bar cannot make a press, so the rod is
    bonded.  Fit audit F14: the hole is the owned .2510 reamer's size with no
    printed band; its ANALYSIS band (.2510-.2515) still lets the largest 1/4
    rod enter with .001 and keeps the loosest pair inside Loctite 638's gap."""
    reamer = geometry.OWNED_CROSS_HOLE_REAMER_MM
    assert spec.CROSS_HOLE_DIA == pytest.approx(reamer) == pytest.approx(6.3754)
    assert spec.CROSS_HOLE_DIA_BAND == pytest.approx((0.0127, 0.0))
    assert spec.DRAWING_PRECISION["CrossHoleProfile"]["CrossHoleDia"] == 4
    assert crossrod.ROD_DIA == pytest.approx(6.35)
    assert ("CrossHoleProfile", "CrossHoleDia") not in model_toleranced_dimensions(part)
    tightest = (spec.CROSS_HOLE_DIA + spec.CROSS_HOLE_DIA_BAND[1]) - (
        crossrod.ROD_DIA + rod_geometry.ROD_DIA_BAND[0]
    )
    loosest = (spec.CROSS_HOLE_DIA + spec.CROSS_HOLE_DIA_BAND[0]) - (
        crossrod.ROD_DIA + rod_geometry.ROD_DIA_BAND[1]
    )
    assert spec.CROSSROD_MIN_CLEARANCE == pytest.approx(tightest)
    assert spec.CROSSROD_MAX_CLEARANCE == pytest.approx(loosest)
    assert tightest == pytest.approx(0.0254)  # .001 in: the rod always enters
    assert loosest == pytest.approx(0.0889)  # .0035 in
    assert loosest <= spec.RETAINING_COMPOUND_MAX_GAP_MM
    assert "INTO MHA-DT-22 HEAD WITH LOCTITE 638" in crossrod.ASSEMBLY_STEP
    for retired in ("MATCH-REAM", "PRESS", "INTERNAL SHOULDERS SHARP"):
        assert retired not in drawing.CROSS_HOLE_CALLOUT
    # The printed clearance is the analysis pair, at least .001 wide and
    # inside the compound's gap.
    assert drawing.CROSSROD_CLEARANCE == (tightest, loosest)
    assert loosest - tightest >= 0.0254
    for retired in ("MATCH-REAM", "PRESS", "INTERNAL SHOULDERS SHARP"):
        assert retired not in spec.DRAWING_NOTES


def test_only_the_two_journal_lands_carry_the_finish_and_no_band() -> None:
    # Owner ruling 2026-11-24, fit audit questions 12 and 13: the journals are
    # made to fit the drilled MHA-DT-14 bores and the bond lands the drilled
    # MHA-DT-01 bore, so their sizes are REFs with no band; the analysis
    # bands span what each fit turns over the drilled range.
    assert spec.JOURNAL_DIA_BAND == (-0.01016, -0.0762)
    assert geometry.BOND_LAND_DIA_BAND == (-0.01016, -0.1016)
    assert spec.SHAFT_DIA_BAND == (-0.01016, -0.09652)
    # Nor does the collar pin hole: the 1/16 drill under DRILLED HOLES
    # (machinist round 1, farm 20261125T180203935Z).
    assert model_toleranced_dimensions(part) == {}
    lands = {
        "front_journal": (spec.FRONT_JOURNAL_Z, spec.JOURNAL_LEN),
        "back_journal": (spec.BACK_JOURNAL_Z, spec.BACK_LAND_LEN),
    }
    assert {finish.key for finish in spec.SURFACE_FINISHES} == set(lands)
    for finish in spec.SURFACE_FINISHES:
        assert finish.roughness_um == 1.6
        assert finish.face.diameter_mm == spec.SHAFT_DIA
        station, length = lands[finish.key]
        assert station < finish.face.contains_z_mm < station + length
    assert set(drawing.JOURNAL_FINISHES) == set(lands)
    for key, (station_z, _symbol_xy, _flank) in drawing.JOURNAL_FINISHES.items():
        station, length = lands[key]
        assert station < station_z < station + length
    # The callout flags note 1: the made-to-fit acceptance (turned last to the
    # measured MHA-DT-14 strap bores, the clearance, and the drum sliding over
    # both journals: owner ruling 2026-11-25, option A).
    assert drawing.JOURNAL_CALLOUT == "SEE NOTE 1"
    # #1038 sheet decision: one 2X diameter on the back land sizes both lands; the
    # front land prints only its two stations.  The size is a REFERENCE.
    assert drawing.DIMENSION_CALLOUTS["BackJournalDia"] is drawing.JOURNAL_CALLOUT
    assert (sheet.JOURNAL_DIA_PREFIX, sheet.JOURNAL_DIA_SUFFIX) == ("2X (<MOD-DIAM>", ")")
    assert "FrontJournalDia" not in sheet.DRAWING_PRECISION_BY_NAME
    assert "FrontJournalDia" not in drawing.DIMENSION_CALLOUTS
    note_1 = " ".join(drawing.SHEET_NOTES.split("\n2. ")[0].split())
    assert note_1 == (
        "1. JOURNALS (2X): TURN LAST TO THE MEASURED MHA-DT-14 STRAP BORES, "
        "CLEARANCE .0010-.0030; MHA-DT-01 DRUM SLIDES OVER BOTH."
    )
    # Each mate by its registry name (cad/config/parts).
    import _config

    assert "STRAP" in _config.parts("dt-pinion-bracket")["title"].upper()
    assert "DRUM" in _config.parts("dt-alignment-pinion")["title"].upper()
    assert "BACK" not in note_1
    # Rule 7: six short rows at most (notes 1-4), left of the title block (x 0.216).
    rows = drawing.SHEET_NOTES.replace("<MOD-DIAM>", "Ø").splitlines()
    assert len(rows) <= 6
    assert drawing.NOTES_XY[0] + max(map(len, rows)) * 0.0026 < 0.216 - 0.010
    assert "MHA-DT-14" not in spec.DRAWING_NOTES
    assert not hasattr(spec, "PART_DATUMS")
    assert not hasattr(spec, "GEOMETRIC_CONTROLS")


def test_each_journal_land_covers_its_strap_with_axial_margin() -> None:
    """The lands must cover the MHA-DT-14 straps where the assembly puts them.
    The back land runs out at the dome root, cut to fit at the back strap's
    outer face (#4713): it covers the strap to that face."""
    import build_dt_drive_train_assembly as assembly

    front_face = assembly.RIG.STRAP_Z_INNER[0] - assembly.ARBOR_Z0
    back_face = assembly.RIG.STRAP_Z_INNER[1] - assembly.ARBOR_Z0
    # 9 mm is the thicker strap the pinion-cluster slice carries.
    for strap_t in {assembly.STRAP_T, 9.0}:
        strap_lo, strap_hi = front_face - strap_t, front_face
        assert strap_lo - spec.FRONT_JOURNAL_Z >= 1.0
        assert spec.FRONT_JOURNAL_Z + spec.JOURNAL_LEN - strap_hi >= 1.0
        assert back_face - spec.BACK_JOURNAL_Z >= 1.0
    assert spec.SHAFT_LEN == pytest.approx(back_face + assembly.STRAP_T)
    # At the drum-forward stop the root sinks the drum's widest air into the
    # bore; the land still bears on the rest of the thinnest strap.
    assert spec.BACK_ROOT_SINK_MAX == pytest.approx(spec.END_PLAY_RANGE[1])
    assert spec.BACK_LAND_BEARING_MIN == pytest.approx(
        geometry.STRAP_T_LIMITS[0] - spec.END_PLAY_RANGE[1]
    )


def test_journal_and_bond_zone_bands_leave_the_intended_fits() -> None:
    import dt_alignment_pinion_spec as drum
    import dt_pinion_bracket_spec as strap

    journal_upper, journal_lower = spec.JOURNAL_DIA_BAND
    strap_upper, strap_lower = strap.ARBOR_BORE_BAND
    # Owner ruling 2026-11-24, fit audit question 12: the strap bores are
    # drilled 5/16 (the DRILLED HOLES row is their analysis band) and the
    # journals are turned to them at .001-.003; the journals' analysis band
    # runs from the smallest bore less the loosest clearance up to .0004
    # under 5/16, so the drum still passes.
    assert strap.ARBOR_BORE_BAND == pytest.approx((0.1016, 0.0))
    assert drawing.JOURNAL_CLEARANCE == pytest.approx((0.0254, 0.0762))
    assert journal_lower == pytest.approx(strap_lower - drawing.JOURNAL_CLEARANCE[1])
    assert journal_upper == pytest.approx(-0.01016)
    assert strap_lower - journal_upper > 0.0
    # Every bore slides on from the back crown, so no zone may exceed 5/16.
    # Owner ruling 2026-11-24, fit audit question 13: the drum bore is
    # drilled 5/16 and the bond lands are turned to it (made to fit), so the
    # lands' analysis band tops out .0004 under 5/16, as the journals', and
    # its loosest pair is the fit's .008, inside Loctite 638's 0.25.
    shaft_upper, shaft_lower = spec.SHAFT_DIA_BAND
    assert shaft_upper == pytest.approx(-0.01016)
    land_upper, land_lower = geometry.BOND_LAND_DIA_BAND
    drum_upper, drum_lower = drum.ARBOR_BORE_BAND
    assert drum.ARBOR_BORE_BAND == pytest.approx((0.1016, 0.0))
    assert land_upper == pytest.approx(-0.01016)
    assert drum_upper - land_lower == pytest.approx(geometry.BOND_FIT_CLEARANCE[1])
    assert drum_upper - land_lower <= 0.25
    # The drum passes over the back journal on its way on (note 1), and the
    # collar over the lands (bore .3125 min): every Ø5/16 zone they cross
    # stays .0004 under 5/16.
    assert drum_lower - journal_upper == pytest.approx(0.01016)
    assert min(drum_lower - journal_upper, drum_lower - land_upper) > 0.0


def test_retired_socket_and_retention_pin_are_not_exported() -> None:
    retired = {
        "RETENTION_HOLE_DIA",
        "RETENTION_PIN_STATION",
        "TUBE_ID",
        "TUBE_OD",
        "TUBE_LEN",
        "WALL_T",
    }
    assert retired.isdisjoint(vars(spec))
    assert "RETENTION PIN" not in spec.CROSS_HOLE_CALLOUT


def test_every_post_import_name_is_carried_by_a_kept_or_moved_dimension() -> None:
    """Offline audit of the names the sheet looks up after the model import."""
    carried = (
        set(drawing.DONOR_KEEP)
        | set(drawing.PRINCIPAL_KEEP)
        | set(drawing.DETAIL_KEEP)
    )
    assert set(drawing.DIMENSION_CALLOUTS) <= carried
    assert set(sheet.DRAWING_PRECISION_BY_NAME) == carried | drawing.UNPRINTED_DIMENSIONS
    # The seat's precision readback expects exactly the printed set (round 1
    # f08277cd raised on the unprinted drum station).
    assert set(drawing.PRINTED_PRECISION_BY_NAME) == carried
    assert set(drawing.DIAMETER_POSITIONS) <= carried
    # Every donor diameter moves to the profile, and nothing else moves.
    assert set(drawing.DIAMETER_POSITIONS) == set(drawing.DONOR_KEEP)
    assert not hasattr(drawing, "DETAIL_DIAMETER_POSITIONS")
    assert {"CrossHoleDia", "HeadCapSagDim", "BackCapSagDim", "OverallLen"} <= carried


def test_back_crown_radius_is_the_model_dimension_not_typed_text() -> None:
    assert spec.DRAWING_DIMENSIONS["BackCapProfile"] == {"BackCapR", "BackCapSagDim"}
    assert "BackCapR" in drawing.PRINCIPAL_KEEP
    assert "BackCapSagDim" not in drawing.DIMENSION_CALLOUTS
    # A word-initial SR: the crossrod's name in the Ø6 callout is not one.
    assert not any(
        re.search(r"\bSR", text) for text in drawing.DIMENSION_CALLOUTS.values()
    )


def test_every_printed_value_is_exact_at_its_authored_inch_places() -> None:
    """#290: every model nominal is the exact decimal of the inch value it
    prints, so the sheet states the model.  The crown sags and the overall
    are REFs and follow from the radii."""
    nominal = {
        "HeadDia": spec.HEAD_DIA,
        "NeckDia": spec.NECK_DIA,
        "HeadLen": spec.HEAD_LEN,
        "NeckLen": spec.NECK_LEN,
        "HeadCapR": spec.HEAD_CAP_R,
        "BackCapR": spec.BACK_CAP_R,
        "CrossHoleDia": spec.CROSS_HOLE_DIA,
        "CrossHoleFromHeadRear": spec.CROSS_HOLE_STATION,
        "PinStationFromHeadRear": spec.PIN_STATION_FROM_HEAD_REAR,
        "BackRimFromHeadRear": spec.BACK_RIM_FROM_HEAD_REAR,
        "FrontJournalFromHeadRear": spec.FRONT_JOURNAL_FROM_HEAD_REAR,
        "BackJournalFromHeadRear": spec.BACK_JOURNAL_FROM_HEAD_REAR,
        "FrontJournalEndFromHeadRear": spec.FRONT_JOURNAL_END_FROM_HEAD_REAR,
        "BondReliefFromHeadRear": spec.BOND_RELIEF_FROM_HEAD_REAR,
        "BondReliefBackFromHeadRear": spec.BOND_RELIEF_BACK_FROM_HEAD_REAR,
        "DrumStationFromHeadRear": spec.DRUM_STATION,
        "BondZoneDia": spec.SHAFT_DIA,
    }
    for name, value in nominal.items():
        places = spec.DRAWING_PRECISION_BY_NAME[name]
        inches = value / 25.4
        assert inches == pytest.approx(round(inches, places), abs=1e-9), name
    # No toleranced .X anywhere: every stack on the sheet reads these lengths.
    # The overall is an untoleranced REF at two places, (9.47), the sum of its
    # printed chain ((.12) + .48 + (8.82) + (.05)).
    assert min(spec.DRAWING_PRECISION_BY_NAME.values()) == 2
    assert spec.DRAWING_PRECISION_BY_NAME["OverallLen"] == 2
    chain = (
        round(spec.HEAD_CAP_SAG / 25.4, 2)
        + round(spec.HEAD_LEN / 25.4, 2)
        + round(spec.BACK_RIM_FROM_HEAD_REAR / 25.4, 2)
        + round(spec.BACK_CAP_SAG / 25.4, 2)
    )
    assert round(spec.OVERALL_LEN / 25.4, 2) == pytest.approx(chain)


def test_the_land_diameter_is_measured_a_short_extension_from_its_line() -> None:
    """Main (aab2b98b): the land diameters were measured at the land's
    head-side end, so their extensions ran 18-25 mm along the flank to the
    text.  The back land's 2X diameter, which sizes both lands, is measured
    at a witness just inside its crown-side end and its line stands 1 mm
    from it, so the extension cannot grow back."""
    assert part.JOURNAL_DIA_POINT_FROM_CROWN_END == drawing.JOURNAL_DIA_POINT_FROM_CROWN_END
    assert 0.0 < part.JOURNAL_DIA_POINT_FROM_CROWN_END <= 3.0
    land_z = spec.BACK_JOURNAL_Z
    point_x = drawing._sheet_x(spec.SHAFT_LEN - part.JOURNAL_DIA_POINT_FROM_CROWN_END)
    line_x = drawing.PRINCIPAL_KEEP["BackJournalDia"][0]
    assert abs(line_x - point_x) <= 0.0015
    crown_end = drawing._sheet_x(spec.SHAFT_LEN)
    head_end = drawing._sheet_x(land_z)
    assert crown_end < line_x < head_end


def test_the_relief_diameter_is_measured_a_short_extension_from_its_line() -> None:
    """#2613: the relief's Ø.28 was measured at its front shoulder point, so
    its extension ran 16 mm along the relief floor to the line.  It is
    measured, as the journals' are, at a 1 mm witness on the floor, the line
    1 mm aft of it, inside the relief."""
    assert part.RELIEF_DIA_POINT_FROM_FRONT == drawing.RELIEF_DIA_POINT_FROM_FRONT
    # The witness runs forward from its measuring point, inside the relief.
    assert (
        0.0
        < part.RELIEF_DIA_POINT_FROM_FRONT - part.JOURNAL_DIA_POINT_LEN
        < part.RELIEF_DIA_POINT_FROM_FRONT
        < spec.BOND_RELIEF_LEN
    )
    point_x = drawing._sheet_x(spec.BOND_RELIEF_Z + part.RELIEF_DIA_POINT_FROM_FRONT)
    line_x = drawing.RELIEF_DIA_XY[0]
    assert 0.0 < point_x - line_x <= 0.0015
    assert drawing.RELIEF_BACK_X < line_x < drawing.RELIEF_FRONT_X


def test_back_journal_diameter_hangs_above_clear_of_the_crown_witnesses() -> None:
    """Below the shaft the back land is boxed in: the station rows' and the
    dome's witnesses run under it, and the land's station witness and Ra
    leader sit on its head side.  Its diameter hangs above, text right of the
    line.  #4713: the land runs out at the dome root, and the dome's (.05)
    hangs below, so nothing else rises beside its line."""
    width, height = drawing._diameter_block_size(drawing.JOURNAL_CALLOUT)
    x, y = drawing.PRINCIPAL_KEEP["BackJournalDia"]
    shaft_top = drawing.PRINCIPAL_CENTER[1] + spec.SHAFT_DIA / 2000.0
    # 12 -> 15 mm: the back Ra symbol now sits between block and shaft.
    assert 0.003 <= (y - height / 2.0) - shaft_top <= 0.015
    # The dome's height witnesses go down, not up beside the line.
    shaft_bottom = drawing.PRINCIPAL_CENTER[1] - spec.SHAFT_DIA / 2000.0
    assert drawing.BACK_CAP_SAG_TEXT_XY[1] < shaft_bottom
    assert x - drawing.BACK_RIM_X >= 0.0015
    detail_left = drawing.DETAIL_LABEL_XY[0] - drawing.DETAIL_LABEL_HALF_WIDTH
    # The two-line callout (r1 of #1685) is ~23 mm wider, and its "2X " (one
    # size for both lands, a #1038 sheet decision) adds ~6.7 mm; the label's own text
    # measured 4.9 mm inside DETAIL_LABEL_HALF_WIDTH on that sheet.
    assert detail_left - (x + width + _COUNT_PREFIX_MM / 1000.0) >= 0.006
    # The land prints no end station of its own: it ends at the dome root,
    # whose (8.82) REF prints in the rows below the 8.25.
    assert "BackJournalEndFromHeadRear" not in sheet.DRAWING_PRECISION_BY_NAME
    _, back_row_y = drawing.PRINCIPAL_KEEP["BackJournalFromHeadRear"]
    _, rim_row_y = drawing.PRINCIPAL_KEEP["BackRimFromHeadRear"]
    assert rim_row_y <= back_row_y - 0.006


def test_back_ra_symbol_hangs_above_the_shaft_clear_of_every_witness() -> None:
    """c6eb7f6f: the back Ra leader's shoulder crossed the 199.9 / 19.0
    witness below the shaft, a line through the symbol (Main).  Above the
    shaft nothing rises from the back land, so the symbol hangs there."""
    edge_z, (symbol_x, symbol_y), flank = drawing.JOURNAL_FINISHES["back_journal"]
    assert flank == "upper"
    assert drawing.JOURNAL_FINISHES["front_journal"][2] == "upper"
    head_end = drawing._sheet_x(spec.BACK_JOURNAL_Z)
    crown_end = drawing._sheet_x(spec.BACK_JOURNAL_Z + spec.BACK_LAND_LEN)
    arrow_x = drawing._sheet_x(edge_z)
    assert crown_end < arrow_x < head_end  # the arrow lands on the land
    left, right, top = drawing.RA_SYMBOL_EXTENT
    shaft_top = drawing.PRINCIPAL_CENTER[1] + spec.SHAFT_DIA / 2000.0
    # A leader rise long enough to carry its arrowhead.
    assert symbol_y - shaft_top >= 0.004
    # The shoulder runs head side from the arrow, right of the diameter line.
    dia_line_x = drawing.BACK_JOURNAL_DIA_POINT_X
    assert dia_line_x + 0.010 < arrow_x < symbol_x
    assert symbol_x + left - dia_line_x >= 0.010
    # Under the back JOURNAL block, with a gap.
    _width, height = drawing._diameter_block_size(drawing.JOURNAL_CALLOUT)
    dia_bottom = drawing.PRINCIPAL_KEEP["BackJournalDia"][1] - height / 2.0
    assert dia_bottom - (symbol_y + top) >= 0.002
    # Clear of the DETAIL A label to its right.
    assert (drawing.DETAIL_LABEL_XY[0] - drawing.DETAIL_LABEL_HALF_WIDTH) - (
        symbol_x + right
    ) >= 0.005


def test_front_ra_symbol_hangs_above_its_land() -> None:
    """#1038 delegated ruling (a) (review of 703211d): the 2.61 row runs below the shaft
    where the front symbol hung (y 0.124, its leader rising to the land), so
    the symbol hangs above the land, where the .79 length used to be, right
    of the bond-zone diameter's line (its gap to the collar pin hole's
    leader: test_collar_pin_leader_slopes_clear_of_the_station_witnesses)."""
    edge_z, (symbol_x, symbol_y), flank = drawing.JOURNAL_FINISHES["front_journal"]
    assert flank == "upper"
    head_end = drawing._sheet_x(spec.FRONT_JOURNAL_Z)
    crown_end = drawing._sheet_x(
        spec.HEAD_REAR_Z + spec.FRONT_JOURNAL_END_FROM_HEAD_REAR
    )
    arrow_x = drawing._sheet_x(edge_z)
    # The arrow lands on the land, clear of the split-line ring at its end.
    assert crown_end + 0.0015 <= arrow_x < head_end
    left, _right, _top = drawing.RA_SYMBOL_EXTENT
    shaft_top = drawing.PRINCIPAL_CENTER[1] + spec.SHAFT_DIA / 2000.0
    assert symbol_y - shaft_top >= 0.004
    # The shoulder runs head side from the arrow; the symbol stays over the
    # land's span, clear of the bond-zone line and its left-hung block.
    assert arrow_x < symbol_x
    assert symbol_x + left - drawing.BOND_ZONE_LINE_X >= 0.005


def test_bond_zone_callout_hangs_above_the_shaft_clear_of_its_neighbours() -> None:
    """At 63468ee9 the BOND ZONE shelf ended 1 mm short of the front JOURNAL
    shelf below the shaft, so a novice could read -0.01/-0.10 as the
    journal's (Main, Fable).  #1038 delegated ruling (b): below the shaft the relief's
    back-shoulder station must drop through where the callout hung, so its
    witness moves to the front bond land and the callout hangs above, left of
    its line, between detail A's label and the front land and under the
    collar pin hole's callout."""
    _width, height = drawing._diameter_block_size(drawing.BOND_CALLOUT)
    x, y = drawing.PRINCIPAL_KEEP["BondZoneDia"]
    assert x == pytest.approx(drawing.BOND_ZONE_LINE_X)
    centre = y - 0.0005
    bottom, top = centre - height / 2.0, centre + height / 2.0
    shaft_top = drawing.PRINCIPAL_CENTER[1] + spec.SHAFT_DIA / 2000.0
    # Short witnesses: the block starts a few mm over the silhouette.
    assert 0.003 <= bottom - shaft_top <= 0.008
    # The text hangs left of its line: the line stands crown side of the
    # measuring point.
    assert x < drawing._sheet_x(spec.BOND_ZONE_DIA_Z)
    label_text_right = (
        drawing.DETAIL_LABEL_XY[0] + drawing.DETAIL_LABEL_HALF_WIDTH - 0.0049
    )
    # r5 (9dc1a4d): one character from the label read as one line; keep a
    # clear gap.
    assert drawing.BOND_ZONE_BLOCK_LEFT_X - label_text_right >= 0.005
    front_land_crown_end = drawing._sheet_x(
        spec.HEAD_REAR_Z + spec.FRONT_JOURNAL_END_FROM_HEAD_REAR
    )
    assert front_land_crown_end - (x + drawing.JOURNAL_DIA_TEXT_OVERHANG) >= 0.003
    # Under the collar pin hole's two-row callout (underline ~3 mm under its
    # text position).
    assert drawing.PRINCIPAL_KEEP["PinHoleDia"][1] - 0.006 - top >= 0.004
    # Its arrows sit between the flanks: an outside tail would hang into the
    # station rows under the shaft.
    assert "BondZoneDia" in drawing.ARROWS_INSIDE


def test_back_bond_land_carries_its_own_diameter_under_the_shaft() -> None:
    """#1038 r8 machinist review (rules 1 and 10): the front bond land's 2X
    reached that land only, so the back one was found by elimination.  Each
    bond land now prints its own size; the back one's block hangs left of its
    line under the shaft, between the 6.80 and 8.25 station witnesses and
    over the 8.25 row."""
    # #1038 r11 machinist review (rule 26, all 3 runs): both lands carry the
    # LOCTITE grade through note 3; farm run 20261117T130901535Z r2 (rule
    # 23): with the clearance.  Owner ruling 2026-11-24, fit audit question
    # 13: the lands are turned to the drilled drum bore, size REF, so note 3
    # prints the made-to-fit acceptance (drawing-guidelines rule 4, form 2).
    assert drawing.DIMENSION_CALLOUTS["BackBondDia"] == drawing.BOND_CALLOUT
    assert drawing.DIMENSION_CALLOUTS["BondZoneDia"] == drawing.BOND_CALLOUT
    assert drawing.BOND_CALLOUT == "SEE NOTE 3"
    assert (sheet.BOND_LAND_DIA_PREFIX, sheet.BOND_LAND_DIA_SUFFIX) == (
        "(<MOD-DIAM>",
        ")",
    )
    note_3 = drawing.SHEET_NOTES.split("\n3. ")[1].split("\n")[0]
    assert note_3 == "LANDS: TURN TO MHA-DT-01 DRUM, LOCTITE 638, CLEARANCE .0020-.0080."
    assert max(drawing.BOND_CLEARANCE) <= spec.RETAINING_COMPOUND_MAX_GAP_MM
    assert min(drawing.BOND_CLEARANCE) > 0.0
    assert sheet.DRAWING_PRECISION_BY_NAME["BackBondDia"] == 4
    assert "BackBondDia" in drawing.ARROWS_INSIDE
    x, y = drawing.PRINCIPAL_KEEP["BackBondDia"]
    assert x == pytest.approx(drawing.BACK_BOND_LINE_X)
    assert x < drawing._sheet_x(sheet.BACK_BOND_DIA_Z)
    width, height = drawing._diameter_block_size(drawing.BOND_CALLOUT)
    width = max(width, drawing.DIA_VALUE_ROW_WIDTH)
    left, right = x - width, x + drawing.JOURNAL_DIA_TEXT_OVERHANG
    land_8_25 = drawing._sheet_x(spec.BACK_JOURNAL_Z)
    assert left - land_8_25 >= 0.0015
    assert drawing.RELIEF_BACK_X - right >= 0.0015
    centre = y - 0.0005
    bottom, top = centre - height / 2.0, centre + height / 2.0
    shaft_bottom = drawing.PRINCIPAL_CENTER[1] - spec.SHAFT_DIA / 2000.0
    assert 0.003 <= shaft_bottom - top <= 0.008
    # Over the 8.25 row's line (~2.8 mm under its text position).
    assert (
        bottom - (drawing.PRINCIPAL_KEEP["BackJournalFromHeadRear"][1] - 0.0028)
        >= 0.010
    )


def test_bond_relief_clears_the_drum_and_leaves_two_bonded_ends() -> None:
    """#2360: only the drum's ends bear; the middle of its bore is clearance."""
    drum_front = spec.DRUM_STATION
    drum_back = spec.DRUM_STATION + spec.DRUM_LEN
    relief_front = spec.BOND_RELIEF_FROM_HEAD_REAR
    relief_back = relief_front + spec.BOND_RELIEF_LEN
    assert drum_front < relief_front < (drum_front + drum_back) / 2.0 < relief_back < drum_back
    assert geometry.BOND_RELIEF_RADIAL_AIR >= geometry.BOND_RELIEF_MIN_RADIAL_AIR
    for overlap in (geometry.FRONT_BOND_OVERLAP_MIN, geometry.BACK_BOND_OVERLAP_MIN):
        assert geometry.bond_torque_capacity(overlap) >= 2.0 * geometry.HAND_TORQUE_NM
    # Both shoulders read directly from the head rear face, the sheet's
    # station datum (#1038 delegated ruling (b): the 2.60 length chained off the 4.20).
    assert spec.DRAWING_DIMENSIONS["BondReliefProfile"] == {
        "BondReliefFromHeadRear",
        "BondReliefBackFromHeadRear",
        "BondReliefDia",
    }
    assert spec.BOND_RELIEF_LEN == pytest.approx(
        spec.BOND_RELIEF_BACK_FROM_HEAD_REAR - spec.BOND_RELIEF_FROM_HEAD_REAR
    )
    # Each shoulder carries one .XX band: the back overlap reads one band.
    assert geometry.BACK_BOND_OVERLAP_MIN == pytest.approx(
        spec.DRUM_STATION
        - spec.DRUM_STATION_BAND
        + spec.DRUM_LEN
        + geometry.DRUM_LEN_BAND[1]
        - spec.BOND_RELIEF_BACK_FROM_HEAD_REAR
        - spec.LINEAR_XX_BAND
    )


def test_bond_relief_dimensions_sit_in_open_sheet_space() -> None:
    """The relief's front station runs in the station rows below the shaft,
    under the 1.82 and 2.61 rows, its text left of the 2.61 witness; its back
    station (#1038 delegated ruling (b)) runs in the next row down, where nothing hangs
    under the shaft across its witness now that the bond-zone callout stands
    above; its diameter hangs below, clear of both shoulder witnesses."""
    x, y = drawing.PRINCIPAL_KEEP["BondReliefFromHeadRear"]
    front_row_y = drawing.PRINCIPAL_KEEP["FrontJournalFromHeadRear"][1]
    end_row_y = drawing.PRINCIPAL_KEEP["FrontJournalEndFromHeadRear"][1]
    back_row_y = drawing.PRINCIPAL_KEEP["BackJournalFromHeadRear"][1]
    assert back_row_y + 0.006 <= y <= end_row_y - 0.006 <= front_row_y - 0.012
    front_land_crown_end = drawing._sheet_x(
        spec.HEAD_REAR_Z + spec.FRONT_JOURNAL_END_FROM_HEAD_REAR
    )
    # Its text (~8.6 mm wide about its position) left of the 2.61 witness.
    assert drawing.RELIEF_FRONT_X + 0.010 < x < front_land_crown_end - 0.008
    back_x, back_y = drawing.PRINCIPAL_KEEP["BondReliefBackFromHeadRear"]
    assert back_row_y + 0.006 <= back_y <= y - 0.006
    assert drawing.RELIEF_BACK_X + 0.010 < back_x < drawing.RELIEF_FRONT_X
    # Above the shaft the collar pin hole's leader would cross it (rule 14):
    # the hole sits inside every head-rear station's span.
    pin_x = drawing._sheet_x(spec.PIN_Z)
    assert drawing.RELIEF_BACK_X < pin_x < drawing._sheet_x(spec.HEAD_REAR_Z)
    # No callout hangs under the shaft across the back shoulder's witness.
    assert drawing.PRINCIPAL_KEEP["BondZoneDia"][1] > drawing.PRINCIPAL_CENTER[1]
    dia_x, dia_y = drawing.PRINCIPAL_KEEP["BondReliefDia"]
    text_left, text_right = (dia_x + d for d in drawing.RELIEF_DIA_TEXT_EXTENT)
    # Either way SolidWorks sets the relief diameter's text, it stands between
    # the two shoulders' witnesses.
    assert drawing.RELIEF_BACK_X + 0.002 <= text_left
    assert text_right <= drawing.RELIEF_FRONT_X - 0.001
    # Rule 7: at most two word rows under the size line.
    assert drawing.BOND_CALLOUT.count("\n") <= 1
    # Its text sits under the shaft, over the station row's line.
    shaft_bottom = drawing.PRINCIPAL_CENTER[1] - spec.SHAFT_DIA / 2000.0
    assert dia_y + 0.010 <= shaft_bottom
    assert dia_y - 0.004 >= y


FENCE = {"center": (0.3132, 0.171), "radius": 0.015, "axis": (-1.0, 0.0)}


def _fence_dim(label: str, *segments):
    from _layout_geometry import AnnotationGeometry

    return AnnotationGeometry(label=label, kind="dim", owner="p", segments=segments)


def test_fence_lets_a_vertical_diameter_line_out_but_not_its_extension_lines() -> None:
    """Run 492a7be5: HeadDia's own vertical line runs up out of the fence to
    its text (allowed, a line crossing a line); a horizontal run off a
    vertical diameter is an extension line and may not leave (Main ruling)."""
    from _layout_geometry import Segment

    to_text = Segment(0.3238, 0.1775, 0.3238, 0.1892)  # the flagged run
    tail = Segment(0.3238, 0.1625, 0.3238, 0.1562)  # the outside-arrow tail
    inside = Segment(0.3190, 0.1785, 0.3250, 0.1785)  # extension, in the fence
    arrows = {"HeadDia": ((0.3238, 0.1775), (0.0, -1.0))}
    head = _fence_dim("HeadDia", to_text, tail, inside)
    drawing._assert_witnesses_clear_of_detail_fence([head], arrows=arrows, **FENCE)
    assert drawing._segment_kind(to_text, arrows["HeadDia"][1]) == "dimension-line"
    assert drawing._segment_kind(inside, arrows["HeadDia"][1]) == "extension-line"

    outward = Segment(0.3190, 0.1785, 0.3420, 0.1785)  # the old Ø15 witness
    with pytest.raises(RuntimeError, match="HeadDia' extension-line"):
        drawing._assert_witnesses_clear_of_detail_fence(
            [_fence_dim("HeadDia", to_text, outward)], arrows=arrows, **FENCE
        )


def test_fence_lets_a_horizontal_station_out_on_its_witnesses_and_line() -> None:
    """A station from the head shoulder measures along the turning axis: its
    vertical extension lines drop to the stack and its horizontal dimension
    line may cross, while a run oblique to it may not."""
    from _layout_geometry import Segment

    witness = Segment(0.3080, 0.1650, 0.3080, 0.1280)  # drops to the stack
    upward = Segment(0.3080, 0.1750, 0.3080, 0.2000)  # still a station witness
    line = Segment(0.2600, 0.1600, 0.3100, 0.1600)  # its own dimension line
    arrows = {"FrontJournalFromHeadRear": ((0.3080, 0.1600), (1.0, 0.0))}
    station = _fence_dim("FrontJournalFromHeadRear", witness, upward, line)
    drawing._assert_witnesses_clear_of_detail_fence([station], arrows=arrows, **FENCE)
    assert drawing._segment_kind(witness, (1.0, 0.0)) == "extension-line"
    assert drawing._segment_kind(line, (1.0, 0.0)) == "dimension-line"

    oblique = Segment(0.3080, 0.1650, 0.3300, 0.1400)
    with pytest.raises(RuntimeError, match="oblique"):
        drawing._assert_witnesses_clear_of_detail_fence(
            [_fence_dim("FrontJournalFromHeadRear", line, oblique)],
            arrows=arrows,
            **FENCE,
        )


def test_fence_judges_an_unread_or_misread_dimension_as_all_extension_lines() -> None:
    from _layout_geometry import Segment

    run = Segment(0.3080, 0.1650, 0.3080, 0.1280)
    with pytest.raises(RuntimeError, match="extension-line"):
        drawing._assert_witnesses_clear_of_detail_fence(
            [_fence_dim("NoArrow", run)], arrows={}, **FENCE
        )
    # A run that stops at the arrow's base still carries the arrow's tip.
    short = Segment(0.3238, 0.1805, 0.3238, 0.1892)
    base = {"Base": ((0.3238, 0.1775), (0.0, -1.0))}
    drawing._assert_witnesses_clear_of_detail_fence(
        [_fence_dim("Base", short)], arrows=base, **FENCE
    )
    # An arrowhead off every one of its own parallel runs is a misread.
    stray = {"Stray": ((0.2000, 0.2000), (0.0, 1.0))}
    with pytest.raises(RuntimeError, match="unreadable"):
        drawing._assert_witnesses_clear_of_detail_fence(
            [_fence_dim("Stray", run)], arrows=stray, **FENCE
        )
    # Leaders are the audit's, not the fence's.
    leader = Segment(0.3238, 0.1650, 0.3238, 0.1920, "leader")
    drawing._assert_witnesses_clear_of_detail_fence(
        [_fence_dim("Led", leader)], arrows={}, **FENCE
    )


# The (.05) back-dome height REF, as measured on the round-6 sheet (text
# position (0.055, 0.220)): its dimension line ran 2.8 mm under its text
# position, from its text tail 6.2 mm left of that position to a right arrow
# tail 6.4 mm past the rim witness; its two witnesses (the rim's 0.6 mm left
# of the rim's `_sheet_x`, the apex's 1.2 mm further left) run from the
# outline 1.0 mm past the line; its "(.05)" text spans 5.0 mm either side of
# its position, from 3.2 mm under it to 3.2 mm over.  Kept relative to the
# rim and the text position, they follow the back end.  #4713: it hangs
# below the shaft (y 166.0 outline).
_RIM_WITNESS_X_MM = drawing.BACK_RIM_X * 1000.0 - 0.6
_SAG_TEXT_POS_X_MM = drawing.BACK_CAP_SAG_TEXT_XY[0] * 1000.0
_SAG_LINE_BELOW_TEXT_MM = 2.8
_SAG_TAIL_END_X_MM = _RIM_WITNESS_X_MM + 6.4
_SAG_TEXT_X_MM = (_SAG_TEXT_POS_X_MM - 5.0, _SAG_TEXT_POS_X_MM + 5.0)
_SAG_TEXT_HALF_HEIGHT_MM = 3.2
_SAG_LINE_Y_MM = drawing.BACK_CAP_SAG_TEXT_XY[1] * 1000.0 - _SAG_LINE_BELOW_TEXT_MM
# Sheet obstacles near the principal view's plain-span diameters, in sheet mm
# as (x0, y0, x1, y1): read off the round-3/6 PDFs and the round-4/5 layout
# audits (fan-out dt-fab-3).  The neck-end witness, the 1.82's head-end
# witness, the front land's diameter line, the front Ra's leader, the
# (.05)'s two witnesses and its dimension line, and detail A's fence edge.
_PRINCIPAL_LINES_MM = (
    (296.0, 96.2, 296.0, 163.8),
    (260.2, 136.2, 260.2, 165.0),
    (241.8, 141.4, 241.8, 166.0),
    (253.2, 124.0, 259.3, 166.0),
    (_RIM_WITNESS_X_MM - 1.2, 166.0, _RIM_WITNESS_X_MM - 1.2, _SAG_LINE_Y_MM - 1.0),
    (_RIM_WITNESS_X_MM, 166.0, _RIM_WITNESS_X_MM, _SAG_LINE_Y_MM - 1.0),
    (_SAG_TEXT_POS_X_MM - 6.2, _SAG_LINE_Y_MM, _SAG_TAIL_END_X_MM, _SAG_LINE_Y_MM),
    (133.6, 227.6, 133.6, 243.0),
)
# A "Ø.3125 -.0004/-.0038" block over a "SEE NOTE 2" row, measured from its
# dimension line on the round-4/5/6 farm sheets: 32.3 mm long whichever side
# SolidWorks runs it, from 7.3 mm under its text position to 6.3 mm over;
# a "2X " prefix adds 6.7 mm (draw_dt_cone_pivot_post, farm run
# 20261101T115401213Z).  Its leader rises at its dimension line from the
# shaft's upper outline (y 174.0) to the block's shoulder.
_DIA_BLOCK_RUN_MM = 32.3
# A REF "(Ø.3125)" over "SEE NOTE n" block (no band), its "SEE NOTE 3" row
# measured 24.5 mm on the v57 sheet, plus the 1 mm the text overhangs its line.
_REF_DIA_BLOCK_RUN_MM = 25.5
_COUNT_PREFIX_MM = 6.7
_DIA_BLOCK_BELOW_MM, _DIA_BLOCK_ABOVE_MM = 7.3, 6.3
_SHAFT_TOP_Y_MM = 174.0
# What reads as a separate line: a gap a print shows (rule 14).
_VISIBLE_GAP_MM = 1.5


def _block_sides(xy: tuple[float, float], run_mm: float) -> dict[str, tuple[float, float, float, float]]:
    """The text block (x0, y0, x1, y1, sheet mm) on each side of the
    dimension line at ``xy`` (sheet metres), with 1 mm of margin."""
    x, y = xy[0] * 1000.0, xy[1] * 1000.0
    y0, y1 = y - _DIA_BLOCK_BELOW_MM - 1.0, y + _DIA_BLOCK_ABOVE_MM + 1.0
    return {
        "left": (x - run_mm - 1.0, y0, x + 1.0, y1),
        "right": (x - 1.0, y0, x + run_mm + 1.0, y1),
    }


def _box_meets_line(box: tuple[float, float, float, float], line: tuple[float, ...]) -> bool:
    lx0, ly0, lx1, ly1 = line
    x0, y0, x1, y1 = box
    return max(lx0, lx1) >= x0 and min(lx0, lx1) <= x1 and max(ly0, ly1) >= y0 and min(ly0, ly1) <= y1


def _crossed_either_side(xy: tuple[float, float], run_mm: float) -> list[str]:
    """Which side's text block meets a known line."""
    return [
        side
        for side, box in _block_sides(xy, run_mm).items()
        if any(_box_meets_line(box, line) for line in _PRINCIPAL_LINES_MM)
    ]


def test_either_side_check_catches_the_collar_span_flips() -> None:
    """Round 4 ran the collar span's block right of its line, over the neck
    witness; round 5, moved left, SolidWorks ran it left, over the front
    land's witnesses and Ra leader.  The check judges both sides at once."""
    round_4 = (drawing._sheet_x(spec.HEAD_REAR_Z + 41.0), 0.154)
    round_5 = (drawing._sheet_x(spec.FRONT_JOURNAL_Z) + 0.0012, 0.154)
    assert "right" in _crossed_either_side(round_4, _DIA_BLOCK_RUN_MM)
    assert "left" in _crossed_either_side(round_5, _DIA_BLOCK_RUN_MM)


def test_back_dome_height_hangs_below_clear_of_the_dome_radius() -> None:
    """Round 6 machinist review C1 (rule 14): the (.05)'s right arrow tail
    ended on the back stub's 2X block leader above the shaft, so the two read
    as one line.  #4713: the stub went with the cut-to-fit back end and the
    (.05) hangs below the back end, on the dome root's and apex's own
    witnesses, under the SR.27 and its note link and left of the 8.25's
    witness, so nothing rises beside the 2X journal diameter's line."""
    assert drawing.PRINCIPAL_KEEP["BackCapSagDim"] == drawing.BACK_CAP_SAG_TEXT_XY
    sag_x, sag_y = (v * 1000.0 for v in drawing.BACK_CAP_SAG_TEXT_XY)
    shaft_bottom = (drawing.PRINCIPAL_CENTER[1] - spec.SHAFT_DIA / 2000.0) * 1000.0
    assert sag_y + _SAG_TEXT_HALF_HEIGHT_MM <= shaft_bottom - 10.0
    # The SR.27's text and its one-row SEE NOTE 4 under it stand over the
    # (.05)'s text.
    sr_x, sr_y = (v * 1000.0 for v in drawing.PRINCIPAL_KEEP["BackCapR"])
    assert drawing.DIMENSION_CALLOUTS["BackCapR"] == "SEE NOTE 4"
    sr_callout_bottom = sr_y - _SAG_TEXT_HALF_HEIGHT_MM - 5.6
    assert sr_callout_bottom - (sag_y + _SAG_TEXT_HALF_HEIGHT_MM) >= _VISIBLE_GAP_MM
    # Its arrow tail stops short of the 8.25 row's back witness and above
    # the (8.82) row.
    back_witness_x = drawing._sheet_x(spec.BACK_JOURNAL_Z) * 1000.0
    assert back_witness_x - _SAG_TAIL_END_X_MM >= 5.0
    _, rim_row_y = drawing.PRINCIPAL_KEEP["BackRimFromHeadRear"]
    assert _SAG_LINE_Y_MM - rim_row_y * 1000.0 >= 10.0
    assert sag_x < drawing.BACK_RIM_X * 1000.0


def test_the_collar_span_carries_its_own_diameter_and_mate() -> None:
    """Round 3 of fan-out dt-fab-3: the span by the head (the collar's, with
    its pin hole) had no diameter on the view and no mate.  Round 5 gave it
    the back stub's 2X diameter, since its own banded block had no room;
    #4713 cut the stub off with the back end, and the REF block, narrower
    than the banded one, prints on the span itself and flags note 2, the
    sliding fit of MHA-DT-33, which slides over the shaft to its pin station."""
    import dt_alignment_pinion_spec as drum
    import dt_pinion_arbor_collar_spec as collar

    stations = {f: s for f, _d, s, _l in sheet.SPAN_REFERENCES}
    lengths = {f: n for f, _d, _s, n in sheet.SPAN_REFERENCES}
    assert set(stations) == {
        "BondZoneReference",
        "BackBondReference",
        "CollarSpanReference",
    }
    span = stations["CollarSpanReference"]
    assert spec.NECK_LEN < span and span + lengths["CollarSpanReference"] < (
        spec.FRONT_JOURNAL_FROM_HEAD_REAR
    )
    assert (sheet.COLLAR_SPAN_DIA_PREFIX, sheet.COLLAR_SPAN_DIA_SUFFIX) == ("(<MOD-DIAM>", ")")
    assert drawing.DIMENSION_CALLOUTS["CollarSpanDia"] == "SEE\nNOTE 2"
    assert sheet.DRAWING_PRECISION_BY_NAME["CollarSpanDia"] == 4
    note_2 = drawing.SHEET_NOTES.split("\n2. ")[1].split("\n")[0]
    # Machinist review r1 (farm run 20261124T110807008Z): the span is made to
    # fit MHA-DT-33 (drawing-guidelines rule 4, form 2), size REF, one
    # acceptance and no printed clearance beside it.
    assert note_2 == "SPAN: TURN TO MHA-DT-33 COLLAR BORE: SLIDES ON BY HAND."
    assert "CLEARANCE" not in note_2
    # The analysis clearance's minimum is the collar spec's own slide-on
    # clearance.
    assert drawing.COLLAR_CLEARANCE[0] == pytest.approx(collar.SLIDE_CLEARANCE_MIN)
    # The traveler's aim (the analysis band's top) stays under the smaller of
    # the collar's and the drum's drilled bores, so both pass the span.
    smallest_bore = min(
        collar.BORE + collar.BORE_BAND[1], drum.BORE_DIA + drum.ARBOR_BORE_BAND[1]
    )
    assert spec.SHAFT_DIA + spec.SHAFT_DIA_BAND[0] < smallest_bore
    # Placement: the line just head side of its measured point, so its text
    # hangs right, between the pin hole and the neck-end witness, clear of
    # every known line, and over the 1.82 row's text.
    x, y = drawing.PRINCIPAL_KEEP["CollarSpanDia"]
    point_x = drawing._sheet_x(sheet.COLLAR_SPAN_DIA_Z)
    assert 0.0 < x - point_x <= 0.0015
    pin_edge_x = drawing._sheet_x(spec.PIN_Z - 0.8)
    assert x - pin_edge_x >= 0.002
    run = 20.0  # "(Ø.3125)" 19 mm on the v57 sheet, plus the 1 mm overhang
    assert "right" not in _crossed_either_side((x, y), run)
    rows = 3
    half = (_DIA_BLOCK_BELOW_MM + _DIA_BLOCK_ABOVE_MM) / 2.0 + 2.8 * (rows - 2)
    shaft_bottom = (drawing.PRINCIPAL_CENTER[1] - spec.SHAFT_DIA / 2000.0) * 1000.0
    row_text_top = (drawing.PRINCIPAL_KEEP["FrontJournalFromHeadRear"][1] + 0.0010) * 1000.0
    assert shaft_bottom - (y * 1000.0 + half) >= 1.5
    assert (y * 1000.0 - half) - row_text_top >= 1.5
    rows_printed = drawing.SHEET_NOTES.replace("<MOD-DIAM>", "Ø").splitlines()
    assert len(rows_printed) <= 6
    assert max(map(len, rows_printed)) <= 70


def test_the_2x_journal_diameters_second_span_carries_a_leadered_tag() -> None:
    """#1038 r9 machinist review (rules 1 and 26): the 2X journal diameter's
    dimension reached one land; the front journal was marked only by its Ra
    symbol.  A native dimension takes one leader, so the second land carries
    a SEE NOTE tag between its two witnesses and over the station rows.  r12
    (rule 14): a leader landing over the block's middle ran into its left
    side through the S, so the landing stands just right of the block and
    meets its right side."""

    tags = drawing.SPAN_TAGS
    assert set(tags) == {"front_journal"}
    assert tags["front_journal"][1] == "SEE\nNOTE 1"
    assert drawing.DIMENSION_CALLOUTS["BackJournalDia"].endswith("SEE NOTE 1")
    left_witness, right_witness = (
        drawing._sheet_x(spec.FRONT_JOURNAL_Z + spec.JOURNAL_LEN),
        drawing._sheet_x(spec.FRONT_JOURNAL_Z),
    )
    shaft_bottom = drawing.PRINCIPAL_CENTER[1] - spec.SHAFT_DIA / 2000.0
    # The 2.61 row's line spans under the front land.
    row_under = drawing.PRINCIPAL_KEEP["FrontJournalEndFromHeadRear"][1] - 0.0028
    landing_z, text, (x, top) = tags["front_journal"]
    landing = drawing._sheet_x(landing_z)
    right = x + drawing.SPAN_TAG_ROW_WIDTH
    assert drawing._model_z(landing) == pytest.approx(landing_z)
    assert x - left_witness >= 0.0015
    assert 0.0005 <= landing - right <= 0.002
    assert right_witness - landing >= 0.0015
    assert max(map(len, text.split("\n"))) <= 6
    assert 0.005 <= shaft_bottom - top <= 0.010
    assert top - drawing.SPAN_TAG_HEIGHT - row_under >= 0.003


def test_bond_zone_diameter_is_a_flank_dimension_on_the_drum() -> None:
    """The end-on Ø8 circle sat in the neck face, so its witnesses crossed the
    neck and the detail fence (run 492a7be5).  The bond zone now carries its
    own Top-plane diameter, printed over its witness, clear of the fence."""
    assert "ShaftProfile" not in spec.DRAWING_DIMENSIONS
    assert spec.DRAWING_DIMENSIONS["BondZoneReference"] == {"BondZoneDia"}
    assert drawing.DIMENSION_CALLOUTS["BondZoneDia"] is drawing.BOND_CALLOUT
    # The bond's mate and its grade print once, on note 3, which both bond
    # lands' callouts link (#1038 r11 machinist review, rule 26); note 1 names
    # the drum only as the journals' slide-over acceptance.
    words = drawing.SHEET_NOTES.split("\n3. ")[1].split()
    assert "LOCTITE" in words and "MHA-DT-01" in words and "DRUM," in words and "638," in words
    assert "BONDED" not in drawing.SHEET_NOTES.split("\n2. ")[0]
    import _config

    assert _config.parts("dt-pinion-bracket")["number"] == drawing.STRAP_NUMBER
    assert _config.parts("dt-pinion-arbor-collar")["number"] == drawing.COLLAR_NUMBER
    # Machinist review r3 of #1685 (blocker): the drum station falls on the
    # front land; each drum end rests on its land at every printed limit.
    # #1038 delegated ruling (a): the front land's inner end is its own 2.61 station, one
    # band (it read the 1.82 and the .79, two bands, before).
    front_min = (spec.FRONT_JOURNAL_END_FROM_HEAD_REAR - spec.LINEAR_XX_BAND) - (
        spec.DRUM_STATION + spec.DRUM_STATION_BAND
    )
    assert front_min == pytest.approx(
        (
            spec.FRONT_JOURNAL_FROM_HEAD_REAR + spec.JOURNAL_LEN - 2 * spec.LINEAR_XX_BAND
        ) - (spec.DRUM_STATION + spec.DRUM_STATION_BAND) + spec.LINEAR_XX_BAND
    )
    back_min = (
        spec.DRUM_STATION
        - spec.DRUM_STATION_BAND
        + geometry.DRUM_LEN
        + geometry.DRUM_LEN_BAND[1]
    ) - (spec.BACK_JOURNAL_FROM_HEAD_REAR + spec.LINEAR_XX_BAND)
    assert spec.DRUM_FRONT_END_ON_JOURNAL_MIN == pytest.approx(front_min)
    assert spec.DRUM_BACK_END_ON_JOURNAL_MIN == pytest.approx(back_min)
    assert min(front_min, back_min) > 0.0
    # Owner ruling 2026-11-25 (option A): the drum's front end seats .19 min
    # (.23 max) on the front journal, which the traveler's remedy reams past.
    assert spec.DRUM_FRONT_END_ON_JOURNAL_MIN / 25.4 == pytest.approx(0.19)
    assert spec.DRUM_FRONT_END_ON_JOURNAL_MAX / 25.4 == pytest.approx(0.23)
    assert spec.DRUM_FRONT_END_ON_JOURNAL_MIN >= spec.DRUM_FRONT_SEAT_FLOOR - 1e-9
    # So the drum covers exactly the span between the journals, and the
    # collar's span by the head (its pin hole) lies outside the drum.
    front_land_end = spec.FRONT_JOURNAL_END_FROM_HEAD_REAR
    assert spec.DRUM_STATION < front_land_end
    assert spec.DRUM_STATION + geometry.DRUM_LEN > spec.BACK_JOURNAL_FROM_HEAD_REAR
    assert spec.PIN_STATION_FROM_HEAD_REAR < spec.FRONT_JOURNAL_FROM_HEAD_REAR
    station = spec.BOND_ZONE_DIA_FROM_HEAD_REAR
    clear = spec.BOND_ZONE_LAND_CLEARANCE
    assert front_land_end + clear <= station
    assert station <= spec.BACK_JOURNAL_FROM_HEAD_REAR - clear
    assert spec.DRUM_STATION < station < spec.DRUM_STATION + geometry.DRUM_LEN
    text_x, _ = drawing.PRINCIPAL_KEEP["BondZoneDia"]
    assert text_x == pytest.approx(
        drawing._sheet_x(spec.BOND_ZONE_DIA_Z) - drawing.JOURNAL_DIA_LINE_OFFSET
    )
    fence_x = drawing._sheet_x(spec.HEAD_CENTER_Z)
    assert fence_x - text_x > drawing.DETAIL_RADIUS_MM / 1000.0 + 0.050


def test_head_diameter_line_stands_between_crown_apex_and_fence() -> None:
    x = drawing.DIAMETER_POSITIONS["HeadDia"][0]
    to_x = drawing._sheet_x
    apex = to_x(spec.HEAD_FRONT_Z - spec.HEAD_CAP_SAG)
    center = to_x(spec.HEAD_CENTER_Z)
    half = spec.HEAD_DIA / 2000.0
    fence = center + (drawing.DETAIL_RADIUS_MM**2 / 1e6 - half**2) ** 0.5
    assert apex + 0.0015 < x < fence - 0.0020


def test_drum_station_stack_derives_the_land_length_and_station_band() -> None:
    """Ruling A on the user's located cluster (option c): with the drum station
    at the .XX band, the lands keep every land end over its strap by 0.5 at
    the worst band corner, at BOTH stops of the fit-up end play; no band is
    tightened (U27)."""
    import dt_alignment_pinion_spec as drum
    import build_dt_drive_train_assembly as assembly
    import dt_pinion_bracket_geometry as strap
    import dt_pinion_bracket_spec

    # The stack's inputs are the parts' and the assembly's own values.
    assert geometry.DRUM_LEN == drum.FACE_WIDTH == assembly.APINION_DRUM_LEN
    assert geometry.STRAP_T == strap.THICKNESS == assembly.STRAP_T
    assert geometry.STRAP_T_LIMITS == dt_pinion_bracket_spec.THICKNESS_LIMITS
    assert spec.STRAP_AXIAL_LOCATION == "pinned-shim-set"
    assert spec.DRUM_STATION == pytest.approx(
        spec.DRUM_STATION_AS_BUILT + spec.DRUM_AFT_SHIFT
    )

    # #290: the land keeps its 20 mm length, snapped to .79; it keeps
    # RIG_MARGIN_SPARE over the 0.5 floor (Main, #858).
    assert spec.JOURNAL_LEN == pytest.approx(20.066)
    assert spec.LAND_OVER_STRAP_REQUIRED == pytest.approx(0.75)
    # The drum's world station is fixed; the printed station is that position
    # from the head rear face, so it follows the face (2.40 at the -0.66 face).
    assert spec.DRUM_STATION_AS_BUILT == pytest.approx(
        spec.DRUM_FRONT_Z_AS_BUILT - spec.HEAD_REAR_Z
    )
    assert spec.DRUM_STATION == pytest.approx(60.96)
    assert spec.DRUM_STATION_BAND == spec.LINEAR_XX_BAND == pytest.approx(0.254)

    import pinion_rig_layout as rig
    from _printed_tolerance import printed_band_mm

    assert (spec.END_PLAY, spec.END_PLAY_RANGE) == (rig.DRUM_END_SHIM, rig.DRUM_END_GAP)
    assert spec.LINEAR_XX_BAND == printed_band_mm(2, unit="in")
    assert spec.HEAD_LEN_BAND == printed_band_mm(2, unit="in")
    assert geometry.DRUM_LEN == rig.DRUM_LEN
    assert geometry.STRAP_T_LIMITS == strap.THICKNESS_LIMITS
    assert (spec.FRONT_JOURNAL_FROM_HEAD_REAR, spec.BACK_JOURNAL_FROM_HEAD_REAR) == (
        pytest.approx(46.228),  # 1.82
        pytest.approx(209.55),  # 8.25 (7.83 at the 5.64 in drum)
    )
    # In the world the lands moved under .03 mm when they snapped to the
    # .01 in grid (45.55 / 198.25 before #290); the #1038 re-pitch's 6.06 in
    # drum then moved the back land 10.668 aft.
    assert (spec.FRONT_JOURNAL_Z, spec.BACK_JOURNAL_Z) == (
        pytest.approx(45.568),
        pytest.approx(208.89),
    )
    assert set(spec.LAND_MARGINS_AT_STOPS) == {"drum forward", "drum aft"}
    for margins in spec.LAND_MARGINS_AT_STOPS.values():
        assert set(margins) == set(spec.LAND_ENDS)
        assert min(margins.values()) >= spec.LAND_OVER_STRAP_REQUIRED - 1e-9
    # The drum never binds between the straps.
    assert spec.END_PLAY_RANGE[0] >= 0.1
    # The drum-end airs are the owner's range for the shim the pinned straps
    # were drilled on (C7: any leaf .010 TO .020).
    assert spec.drum_total_air() == spec.END_PLAY_RANGE
    assert spec.END_PLAY_RANGE[0] <= spec.END_PLAY <= spec.END_PLAY_RANGE[1]
    # The lands are centred on their straps (to the printed .01 in) with the
    # drum mid-way through its play.
    air = spec.END_PLAY / 2.0
    front_mid = spec.FRONT_JOURNAL_FROM_HEAD_REAR + spec.JOURNAL_LEN / 2.0
    back_mid = spec.BACK_JOURNAL_FROM_HEAD_REAR + spec.JOURNAL_LEN / 2.0
    front_strap_mid = spec.DRUM_STATION - air - geometry.STRAP_T / 2.0
    back_strap_mid = spec.DRUM_STATION + geometry.DRUM_LEN + air + geometry.STRAP_T / 2.0
    assert abs(front_mid - front_strap_mid) <= 0.127 + 1e-9
    assert abs(back_mid - back_strap_mid) <= 0.127 + 1e-9


def test_drum_station_is_the_assembly_setting_not_printed_here() -> None:
    """Codex P1 on #814: notes never carry dimensions.  Main's ruling (a):
    MHA-DT-00 carries the drum-station setting band on its own model
    dimension.  Screen f21dfcdd C1 (rule 7): the arbor's (2.40) with its
    DRUM STATION words was an assembly instruction on a part sheet, so the
    arbor no longer prints it; the model keeps the dimension."""
    import dt_drum_station_setting_spec as setting

    assert spec.DRAWING_NOTES == "INSIDE CORNERS R.010 MAX. CENTRES OK."
    assert spec.DRAWING_DIMENSIONS["DrumStationReference"] == {"DrumStationFromHeadRear"}
    assert "DrumStationFromHeadRear" in drawing.UNPRINTED_DIMENSIONS
    assert "DrumStationFromHeadRear" not in drawing.PRINCIPAL_KEEP
    assert "DrumStationFromHeadRear" not in drawing.REFERENCE_LENGTHS
    assert "DrumStationFromHeadRear" not in drawing.DIMENSION_CALLOUTS
    assert "DrumStationReference" not in drawing.REFERENCE_WITNESSES
    assert not any(
        name == "DrumStationFromHeadRear" for _feature, name in model_toleranced_dimensions(part)
    )
    # MHA-DT-00's setting names the arbor's head rear face and the drum's
    # front end.
    words = " ".join(setting.DIMENSION_CALLOUTS[setting.DIMENSION].split())
    assert "MHA-DT-22 HEAD REAR FACE" in words and "MHA-DT-01 FRONT END" in words
    assert spec.SETTING_DRAWING_NUMBER == "MHA-DT-00"
    # The bond step works to the setting, and MHA-DT-00 (the one sheet that
    # prints it) cites the sheet carrying that setting's dimension.
    import draw_dt_drive_train_assembly as package

    assert "DRUM FRONT END AT THE DRUM STATION SETTING" in spec.ASSEMBLY_STEP
    bond = package._DRUM_BOND_STEP
    assert bond is spec.ASSEMBLY_STEP
    printed = package.rig_steps(pivot_blocks=2, cams=2, slotted=4)
    sheet = package.SHEET_NAMES[package.BANK_SETTINGS_SHEET - 1]
    assert "MHA-DT-01 STATION SETTINGS" in sheet
    # Round 13: the station is named by its view on that sheet.
    assert (
        f"SLIDE MHA-DT-01 ON DRY TO ITS VIEW {package.DRUM_VIEW_LETTER} STATION "
        f"(SHEET {package.BANK_SETTINGS_SHEET})."
        in " ".join(printed.split())
    )
    # One band: the assembly setting reads the arbor's, and every stack does.
    assert setting.DIMENSION_BANDS[setting.DIMENSION] == (
        spec.DRUM_STATION_BAND,
        -spec.DRUM_STATION_BAND,
    )
    assert spec.DRUM_STATION_BAND == spec.LINEAR_XX_BAND
    assert setting.DRUM_FRONT_END_Z - setting.HEAD_REAR_FACE_Z == pytest.approx(
        spec.DRUM_STATION
    )


def test_lengths_carry_their_value_and_band_only() -> None:
    """Rule 7 (screen f21dfcdd C4, C5, C7): a length or location carries its
    value and band, no words; the extension lines show the end points.  The
    cut-to-fit dome root's REF links note 4, which says where the root goes
    (machinist review r1 of #4713, [dwg.spec.notes]; the MHA-DT-13 precedent)."""
    for name in (
        "OverallLen", "BackCapSagDim",
        "PinStationFromHeadRear", "FrontJournalFromHeadRear",
        "FrontJournalEndFromHeadRear", "BackJournalFromHeadRear",
    ):
        assert name not in drawing.DIMENSION_CALLOUTS, name
    assert drawing.DIMENSION_CALLOUTS["BackRimFromHeadRear"] == "SEE NOTE 4"
    assert "BackRimFromHeadRear" in drawing.REFERENCE_LENGTHS
    note_4 = drawing.SHEET_NOTES.split("\n4. ")[1]
    assert note_4 == (
        "SUPPLY 9.60 MIN LONG; CUT TO FIT AND DOME AT ASSEMBLY,\n"
        "   DOME ROOT AT BACK MHA-DT-14 OUTER FACE."
    )
    assert spec.SUPPLY_LEN == pytest.approx(9.60 * 25.4)


def test_front_land_ends_are_baseline_stations_in_an_open_row() -> None:
    """Machinist review of 703211d (rules 10/11, 2 of 3 runs): the front
    land's crown-side end was located only by the .79 chained off the 1.82.
    #1038 delegated ruling (a) (Repitch1038 as integration owner under the
    owner's 2026-11-11 re-pitch rulings): it prints as its own 2.61 station from the head
    rear face, as the back land's 9.04 does; the land's length is the
    difference of two .XX stations."""
    assert spec.DRAWING_DIMENSIONS["FrontJournalReference"] == {
        "FrontJournalFromHeadRear",
        "FrontJournalEndFromHeadRear",
    }
    assert "FrontJournalLen" not in sheet.DRAWING_PRECISION_BY_NAME
    assert spec.FRONT_JOURNAL_END_FROM_HEAD_REAR == pytest.approx(66.294)  # 2.61
    band = spec.LINEAR_XX_BAND
    shortest = (spec.FRONT_JOURNAL_END_FROM_HEAD_REAR - band) - (
        spec.FRONT_JOURNAL_FROM_HEAD_REAR + band
    )
    assert shortest == pytest.approx(spec.JOURNAL_LEN - 2.0 * band)  # .79 -.02
    # The land's inner end reads one band: its worst margin over the strap,
    # drum hard forward, is the drum's front-end overlap on it.
    front_inboard = min(m["front inboard"] for m in spec.LAND_MARGINS_AT_STOPS.values())
    assert front_inboard == pytest.approx(spec.DRUM_FRONT_END_ON_JOURNAL_MIN)
    assert front_inboard >= spec.LAND_OVER_STRAP_REQUIRED
    # The 2.61 row runs between the 1.82's and the 4.20's, its text right of
    # the 1.82's head-end witness and left of the neck-end witness.
    x, y = drawing.PRINCIPAL_KEEP["FrontJournalEndFromHeadRear"]
    _, front_row_y = drawing.PRINCIPAL_KEEP["FrontJournalFromHeadRear"]
    _, relief_row_y = drawing.PRINCIPAL_KEEP["BondReliefFromHeadRear"]
    assert relief_row_y + 0.006 <= y <= front_row_y - 0.006
    assert drawing._sheet_x(spec.FRONT_JOURNAL_Z) + 0.006 <= x
    assert x <= drawing._sheet_x(spec.NECK_END_Z) - 0.008
    # Nothing hangs under the land between its two station witnesses: one 2X
    # diameter on the back land sizes both lands, and the front Ra symbol
    # hangs above the shaft.
    assert "FrontJournalDia" not in drawing.PRINCIPAL_KEEP
    assert drawing.JOURNAL_FINISHES["front_journal"][2] == "upper"


def test_drum_station_witness_starts_on_the_flank_not_the_axis() -> None:
    """c3419623: from an axis point the drum station's sheet witness drew a
    4 mm stub inside the Ø8 silhouette that read as a step (Main)."""

    assert part.DRUM_STATION_POINT_X == pytest.approx(spec.SHAFT_DIA / 2.0)


def test_reference_witnesses_are_drawn_in_the_outline_black() -> None:
    """5471a6ef: both standalone reference sketches' flank witnesses printed in
    the default construction grey over the black Ø8 outline, a break a
    machinist reads as a groove (Main)."""

    assert set(drawing.REFERENCE_WITNESSES) == {
        "BondZoneReference",
        "BackBondReference",
        "CollarSpanReference",
    }
    assert drawing.REFERENCE_WITNESS_COLOR == 0
    assert part.SPAN_REFERENCES is sheet.SPAN_REFERENCES
    for feature, dimension, station, length in sheet.SPAN_REFERENCES:
        z0, z1 = drawing.REFERENCE_WITNESSES[feature]
        assert z0 == pytest.approx(spec.HEAD_REAR_Z + station)
        assert z1 - z0 == pytest.approx(length)
        assert sheet.DRAWING_DIMENSIONS[feature] == {dimension}


def _outline_raster(core: int):
    from PIL import Image, ImageDraw

    # 1 px per mm on a 100 x 50 mm sheet; the outline runs along sheet y = 20.
    raster = Image.new("L", (100, 50), 255)
    pen = ImageDraw.Draw(raster)
    pen.line([(0, 29), (99, 29)], fill=0)
    pen.line([(0, 30), (99, 30)], fill=0)
    pen.line([(40, 29), (44, 29)], fill=core)
    pen.line([(40, 30), (44, 30)], fill=core)
    return raster


def test_outline_raster_check_flags_a_grey_witness_and_passes_black() -> None:
    spans = {"DrumStationReference": ((0.039, 0.020), (0.045, 0.020))}
    grey = drawing._broken_outline_columns(_outline_raster(128), spans, (0.100, 0.050))
    assert grey == {"DrumStationReference": [40, 41, 42, 43, 44]}
    assert drawing._broken_outline_columns(_outline_raster(0), spans, (0.100, 0.050)) == {}


def test_drum_station_matches_the_assembled_drum_on_the_arbor() -> None:
    """The drum is bonded at the printed station, so BDT derives ARBOR_Z0 from
    the fit-up stack's drum station (Codex #854/#858 P1) and the assembly
    carries the printed station."""
    import build_dt_drive_train_assembly as assembly

    shoulder_z = assembly.ARBOR_Z0 + spec.HEAD_REAR_Z
    assert assembly.APINION_Z_FRONT - shoulder_z == pytest.approx(spec.DRUM_STATION)


def test_journal_lands_cover_their_straps_in_the_pose() -> None:
    # Codex #854 review (Main): the released "arbor back end at 91.25"
    # landmark became a nominal check ~13.75 clear that could never fire.
    # What matters is that each land covers its strap past both faces in the
    # saved pose; the assembly stack test asserts it and this checks the pose
    # margins.  #4713: the back land runs out at the dome root, flush with the
    # back strap's outer face, so only its inboard margin stands.
    import build_dt_drive_train_assembly as assembly
    import pinion_rig_layout as rig

    front = assembly.ARBOR_Z0 + spec.FRONT_JOURNAL_Z
    back = assembly.ARBOR_Z0 + spec.BACK_JOURNAL_Z
    margins = [
        rig.STRAP_Z_OUTER[0] - front,
        front + spec.JOURNAL_LEN - rig.STRAP_Z_INNER[0],
        rig.STRAP_Z_INNER[1] - back,
    ]
    assert min(margins) >= spec.MIN_LAND_OVER_STRAP
    assert back + spec.BACK_LAND_LEN == pytest.approx(rig.STRAP_Z_OUTER[1])


def test_drum_runs_in_the_shim_the_straps_were_drilled_on() -> None:
    # Main (#858, ruling 3): the E-a pins freeze the strap spacing where the
    # shaft is match-drilled, so the drum's running clearance is whatever the
    # drilling set-up leaves: the rig's shim at the drum's front end, which
    # MHA-DT-00's SHAFT DRILL SET prints: any one leaf .010 TO .020 (owner
    # ruling 2026-11-24, audit part 2 C7).  The drum keeps its end-play floor
    # over the whole range and never binds (Main, #858); the planning spare
    # went with the owner's range (owner ruling 2026-11-24 (C7): "Yes: ranges,
    # longer flats, no leaf miking.").  The rig's own stacks
    # and step wording are pinned by its tests, not here.
    import pinion_rig_layout as rig

    assert spec.drum_total_air() == pytest.approx(rig.DRUM_END_GAP)
    assert spec.drum_total_air()[0] >= spec.MIN_END_PLAY
    assert rig.STRAP_Z_INNER[1] - rig.STRAP_Z_INNER[0] == pytest.approx(
        rig.DRUM_LEN + rig.DRUM_END_SHIM, abs=1e-9
    )
    assert rig.DRUM_BACK_Z == rig.STRAP_Z_INNER[1]
    assert rig.DRUM_END_GAP == rig.FRONT_BLOCK_GAP == rig.leaf_gap(rig.SMALL_LEAF_RANGE)
    assert spec.drum_total_air()[0] - spec.MIN_END_PLAY == pytest.approx(0.1413, abs=5e-4)
    assert rig.DRUM_FRONT_Z - rig.STRAP_Z_INNER[0] == pytest.approx(rig.DRUM_END_SHIM)


class _SketchFeature:
    def __init__(self) -> None:
        self.Visible = 2  # swVisibilityState_e: shown


class _PartDoc:
    def __init__(self, names) -> None:
        self.features = {name: _SketchFeature() for name in names}

    def FeatureByName(self, name):  # noqa: N802 - the COM member name
        return self.features.get(name)


def _run_blank(monkeypatch, module, sketches, *, blanks: bool) -> list[str]:
    doc = _PartDoc(sketches)
    blanked: list[str] = []

    def fake_blank(_adapter, name) -> None:
        blanked.append(name)
        if blanks:
            doc.features[name].Visible = 1  # swVisibilityState_e: hidden

    monkeypatch.setattr(module, "blank_sketch", fake_blank)
    monkeypatch.setattr(module, "_early_bound", lambda obj, _interface: obj)
    module.blank_reference_sketches(SimpleNamespace(currentModel=doc), sketches)
    return blanked


def test_every_dimension_carrying_reference_sketch_is_saved_hidden() -> None:
    # #880 (Main, via dtrefactor): the arbor's reference sketches rendered as
    # grey dots and lines in the drive-train; the part saves them hidden.
    expected = {
        "FrontJournalReference",
        "BackJournalReference",
        "BackRimReference",
        "BondZoneReference",
        "BackBondReference",
        "CollarSpanReference",
        "DrumStationReference",
        "PinStationReference",
        "CrossHoleStationReference",
        "OverallReference",
    }
    assert set(sheet.REFERENCE_SKETCHES) == expected
    assert len(sheet.REFERENCE_SKETCHES) == len(expected)
    assert expected == {name for name in sheet.DRAWING_DIMENSIONS if name.endswith("Reference")}
    assert set(spec.REFERENCE_SKETCHES) == expected - {
        "BackBondReference",
        "CollarSpanReference",
    }


def test_reference_sketch_blank_reads_every_sketch_back_hidden(monkeypatch) -> None:
    blanked = _run_blank(monkeypatch, _sketch, spec.REFERENCE_SKETCHES, blanks=True)
    assert blanked == list(spec.REFERENCE_SKETCHES)
    with pytest.raises(RuntimeError, match="FrontJournalReference still visible"):
        _run_blank(monkeypatch, _sketch, spec.REFERENCE_SKETCHES, blanks=False)


def test_profile_imports_the_hidden_reference_dimensions_per_view() -> None:
    # The profile is a projected view: _drawing_hidden_sketches shows each
    # childless part-hidden owner in that view before its targeted import.
    assert drawing.DRAWING_DIMENSIONS is sheet.DRAWING_DIMENSIONS
    # Every other reference sketch prints on the profile, so each one the view shows
    # keeps a dimension there; the donor dimensions none of them, so the part
    # need not show them (no part_sketches_shown).  The cross-hole station
    # alone prints in detail A, whose import shows its owner the same way.
    reference_dims = set().union(
        *(spec.DRAWING_DIMENSIONS[name] for name in spec.REFERENCE_SKETCHES)
    )
    in_detail = {"CrossHoleFromHeadRear"}
    assert reference_dims - in_detail - drawing.UNPRINTED_DIMENSIONS <= set(
        drawing.PRINCIPAL_KEEP
    )
    assert reference_dims & set(drawing.DETAIL_KEEP) == in_detail
    assert not reference_dims & set(drawing.DONOR_KEEP)


def test_head_neighbours_clear_the_integral_head() -> None:
    """Main's ruling on the 11.5 head: every assembly body around the arbor
    head keeps its clearance.  Forward, the crank hub (the arm's separate hub
    reaches farther aft than the arm, 08b504bd9); aft, the lever throw plane;
    and the swing-rig bodies (lever hub, front pivot block, lift rod, pivot
    shaft, front strap) against the head's own band.  The named guards live in
    test_dt_drive_train_assembly_stack.py."""
    import build_dt_drive_train_assembly as assembly

    head_lo, head_hi = assembly._GRIP_HEAD_Z
    assert head_lo == pytest.approx(
        assembly.ARBOR_Z0 + spec.HEAD_FRONT_Z - spec.HEAD_CAP_SAG
    )
    assert head_hi == pytest.approx(assembly.ARBOR_Z0 + spec.NECK_END_Z)
    crank = head_lo - (assembly.CRANK_ARM_Z0 + assembly.ARM_THICKNESS)
    lever_plane = assembly._LEV_Z[0] - head_hi
    names = {what for _lo, _hi, what in assembly._SWING_RIG_BANDS}
    assert names == {
        "lever hub",
        "front pivot block",
        "lift rod",
        "pivot shaft",
        "front strap",
    }
    rig = min(lo - head_hi for lo, _hi, _what in assembly._SWING_RIG_BANDS)
    for margin in (crank, lever_plane, rig):
        assert margin >= 0.25
def test_collar_pin_hole_is_a_drilled_spring_pin_hole_clear_of_the_front_land() -> None:
    """R1a (user, 2026-09-24): the MHA-DT-33 collar's 1/16 in spring-pin hole.

    It prints the 1/16 drill under the title block's DRILLED HOLES (the drive
    trial is its acceptance), stands at a .XX station from the head rear face,
    never enters the front land or its Ra 63 run-out at the worst corner, and
    leaves the .080 in web target of steel beside it.
    """
    import dt_pinion_arbor_pin_spec as pin_hole
    import dt_vn_pinion_strap_pin_spec as strap_pin

    # One pin family and one drill for the whole rig (pinioncluster's E-a).
    assert pin_hole.PIN_HOLE_DIA == strap_pin.HOLE_DIA == pytest.approx(25.4 / 16.0)
    # Machinist round 1 (farm 20261125T180203935Z; rule 4, form 2): no band
    # of its own, the title block's DRILLED HOLES (.0625-.0665); a hole the
    # pin enters by hand fails the drive trial.
    from _printed_tolerance import drilled_oversize_mm

    assert pin_hole.PIN_HOLE_DIA_BAND == (drilled_oversize_mm(unit=pin_hole.UNIT), 0.0)
    assert pin_hole.PIN_HOLE_DIA_MAX / 25.4 == pytest.approx(0.0665)
    assert pin_hole.PIN_HOLE_DIA_BAND != strap_pin.HOLE_BAND
    import _config

    assert pin_hole.PIN_NUMBER == _config.parts("dt-vn-pinion-strap-pin")["number"]
    assert spec.PIN_STATION_FROM_HEAD_REAR == pytest.approx(38.1)  # 1.50
    assert spec.PIN_STATION_BAND == spec.LINEAR_XX_BAND
    assert spec.PIN_Z == pytest.approx(spec.HEAD_REAR_Z + 38.1)
    for margin in (
        pin_hole.PIN_HOLE_LAND_CLEARANCE,
        pin_hole.PIN_HOLE_NECK_CLEARANCE,
        pin_hole.PIN_HOLE_LIGAMENT_WORST,
    ):
        assert margin >= WALL_TARGET_MM
    assert spec.DRAWING_DIMENSIONS["PinHoleProfile"] == {"PinHoleDia"}
    assert spec.DRAWING_DIMENSIONS["PinStationReference"] == {"PinStationFromHeadRear"}
    assert part.V_PIN_HOLE > 0.0


def test_collar_pin_dimensions_stand_above_the_shaft_clear_of_the_front_ra() -> None:
    """Below the shaft x 0.269 lies inside every head-rear station's span, so
    the pin hole's station and diameter both stand above it: the station
    over the Ø15's text row, the diameter's underline well over the front
    land's Ra symbol (#1038 sheet layout: now above the land)."""
    pin_x = drawing._sheet_x(spec.PIN_Z)
    head_rear_x = drawing._sheet_x(spec.HEAD_REAR_Z)
    axis_y = drawing.PRINCIPAL_CENTER[1]
    station_x, station_y = drawing.PRINCIPAL_KEEP["PinStationFromHeadRear"]
    dia_x, dia_y = drawing.PRINCIPAL_KEEP["PinHoleDia"]
    assert pin_x < station_x < head_rear_x
    assert station_y > drawing.DIAMETER_POSITIONS["HeadDia"][1] + 0.010
    assert dia_x < pin_x
    assert dia_y > station_y + 0.010
    ra_top = drawing.FRONT_RA_XY[1] + drawing.RA_SYMBOL_EXTENT[2]
    assert dia_y + _underline_from_position(PIN_CALLOUT_ROWS) > ra_top + 0.025
    assert min(station_y, dia_y) > axis_y


def test_collar_pin_hole_callout_makes_the_pin_its_own_gauge() -> None:
    """R5 machinist review (blocker, rule 4) read '.0625 +.0025/.0000' as a
    clearance fit on a 1/16 pin.  Fit audit F15 (the pin is the gauge) + #2378:
    the arbor hole is match-drilled through MHA-DT-33 at assembly and the pin
    must drive (no gauge pin, no printed interference)."""
    assert drawing.DIMENSION_CALLOUTS["PinHoleDia"].splitlines() == [
        "1/16 MATCH-DRILL THRU",
        "AT ASSEMBLY IN MHA-DT-33",
    ]
    assert not hasattr(drawing, "PIN_HOLE_INTERFERENCE")


# pc-r10 (37495ac47) layout audit, sheet mm: the three-line collar-pin
# callout set at (0.250, 0.222) underlined at y 211.9, its leader ran
# (269.1,170.8) -> (280.1,211.9); the station text set at (0.288, 0.207)
# boxed [274.5,201.4]..[301.7,204.9].
PC_R10_PIN_CALLOUT_XY = (0.250, 0.222)
# A two-row callout's underline sits 10.1 mm under its position (pc-r10
# above; R5, set at 0.2255, 215.5).  The block centres on its position, so
# each further row lowers it half the 5.5 mm row pitch: the three-row
# callout at 0.2272 underlined at 214.4 (run 20261117T135248809Z).
TWO_ROW_UNDERLINE_FROM_POSITION = -0.0101
ROW_PITCH = 0.0055
PIN_CALLOUT_ROWS = len(drawing.PIN_HOLE_CALLOUT.splitlines())
PIN_LEADER_START_Y_FROM_AXIS = 0.0008
STATION_TEXT_BOX_FROM_POSITION = (-0.0135, 0.0137, -0.0056, -0.0021)
LEADER_TEXT_CLEARANCE = 0.0015


def _underline_from_position(rows: int) -> float:
    return TWO_ROW_UNDERLINE_FROM_POSITION - (rows - 2) * ROW_PITCH / 2.0


def test_underline_model_replays_the_measured_renders() -> None:
    assert 0.222 + _underline_from_position(2) == pytest.approx(0.2119)
    assert 0.2272 + _underline_from_position(3) == pytest.approx(0.2144, abs=1e-4)


def _pin_leader_elbow(
    dia_xy: tuple[float, float], rows: int = PIN_CALLOUT_ROWS
) -> tuple[float, float]:
    """Where the collar-pin callout's underline bends into its leader."""
    return (
        dia_xy[0]
        + drawing.PIN_HOLE_CALLOUT_CENTRE_DX
        + drawing.PIN_HOLE_CALLOUT_WIDTH / 2.0,
        dia_xy[1] + _underline_from_position(rows),
    )


def _pin_leader_x_at(
    dia_xy: tuple[float, float], y: float, rows: int = PIN_CALLOUT_ROWS
) -> float:
    """Sheet x of the collar-pin hole's leader at height ``y``."""
    start = (
        drawing._sheet_x(spec.PIN_Z) + drawing.PIN_HOLE_LEADER_ARROW_DX,
        drawing.PRINCIPAL_CENTER[1] + PIN_LEADER_START_Y_FROM_AXIS,
    )
    elbow = _pin_leader_elbow(dia_xy, rows)
    return start[0] + (elbow[0] - start[0]) * (y - start[1]) / (elbow[1] - start[1])


def test_collar_pin_leader_slopes_clear_of_the_station_witnesses() -> None:
    """The callout's x follows its width: the bend stands PIN_HOLE_LEADER_RUN
    left of the hole.  Machinist review r1 of #1685: bent square over the
    hole, the leader ran down the 38.0's hole-end witness; sloped, it meets
    the 38.0 line well inside that witness and passes right of the front
    land's Ra symbol (#1038 sheet layout: above the land)."""
    elbow_x, _ = _pin_leader_elbow(drawing.PRINCIPAL_KEEP["PinHoleDia"])
    arrow_x = drawing._sheet_x(spec.PIN_Z) + drawing.PIN_HOLE_LEADER_ARROW_DX
    assert elbow_x == pytest.approx(arrow_x - drawing.PIN_HOLE_LEADER_RUN, abs=1e-9)
    hole_x = drawing._sheet_x(spec.PIN_Z)
    station_line_y = drawing.PRINCIPAL_KEEP["PinStationFromHeadRear"][1] - 0.0056
    pin_dia_xy = drawing.PRINCIPAL_KEEP["PinHoleDia"]
    assert hole_x - _pin_leader_x_at(pin_dia_xy, station_line_y) >= 0.006
    ra_x, ra_y = drawing.FRONT_RA_XY
    _left, right, top = drawing.RA_SYMBOL_EXTENT
    for y in (ra_y, ra_y + top):
        assert _pin_leader_x_at(pin_dia_xy, y) - (ra_x + right) >= 0.003
    assert "PinStationFromHeadRear" in drawing.ARROWS_INSIDE
    # The underline starts right of detail A's view box (r1 of #1685: its
    # outline ended at x 192.8).
    assert elbow_x - drawing.PIN_HOLE_CALLOUT_WIDTH > 0.1928


# pc-r11 (0c5636eab) render, sheet mm: detail A's "(3.0)" text set at
# (0.205, 0.210) boxed [200.3,207.9]..[209.6,211.2]; the collar-pin underline
# at 211.9 began at 210.4, so the (3.0) read as the callout's first word.
# Run 20261117T135248809Z's PDF boxes the same text, now "(.12)", to 211.8
# with its parentheses.
CROWN_SAG_TEXT_TOP_FROM_POSITION = 0.0018
UNDERLINE_OVER_TEXT_CLEARANCE = 0.003


def test_collar_pin_underline_stands_clear_above_the_crown_sag_text() -> None:
    sag_top = (
        drawing.DETAIL_KEEP["HeadCapSagDim"][1] + CROWN_SAG_TEXT_TOP_FROM_POSITION
    )
    underline = _pin_leader_elbow(drawing.PRINCIPAL_KEEP["PinHoleDia"])[1]
    assert underline - sag_top >= UNDERLINE_OVER_TEXT_CLEARANCE
    # Positive controls: pc-r11's two-row callout at y 0.222 sat 0.7 mm over
    # the text, and run 20261117T135248809Z's three rows at 0.2272 2.6 mm.
    x = drawing.PRINCIPAL_KEEP["PinHoleDia"][0]
    assert (
        _pin_leader_elbow((x, 0.222), rows=2)[1] - sag_top
        < UNDERLINE_OVER_TEXT_CLEARANCE
    )
    assert (
        _pin_leader_elbow((x, 0.2272), rows=3)[1] - sag_top
        < UNDERLINE_OVER_TEXT_CLEARANCE
    )


def test_collar_pin_leader_drops_clear_of_the_station_text() -> None:
    """pc-r10's blocking finding: the MHA-145 line widened the callout, its
    leader's elbow moved right with it, and the leader crossed "COLLAR PIN".
    The leader must pass left of the station text over the text's height."""
    station = drawing.PRINCIPAL_KEEP["PinStationFromHeadRear"]
    left, _right, bottom, top = STATION_TEXT_BOX_FROM_POSITION
    text_left = station[0] + left
    for y in (station[1] + bottom, station[1] + top):
        x = _pin_leader_x_at(drawing.PRINCIPAL_KEEP["PinHoleDia"], y)
        assert x <= text_left - LEADER_TEXT_CLEARANCE, (y, x, text_left)
    # Positive control: the pc-r10 position crosses the text, as the audit saw.
    assert _pin_leader_x_at(PC_R10_PIN_CALLOUT_XY, station[1] + top, rows=2) > text_left


# Measured witness overshoot past a dimension line: c486b6e1's NeckDia line
# at x 294.5 had its witnesses end at 293.5.
WITNESS_OVERSHOOT_M = 0.001


def _neck_text_box(xy: tuple[float, float]) -> tuple[float, float, float, float]:
    left, right, bottom, top = drawing.NECK_DIA_TEXT_BOX_FROM_POSITION
    return xy[0] + left, xy[0] + right, xy[1] + bottom, xy[1] + top


def test_neck_text_box_is_the_audit_box_stacktop_dbe47ae3_measured() -> None:
    # Text at (0.300, 0.194) audited as [284.4,191.2]..[311.5,194.7] mm.
    box = _neck_text_box((0.300, 0.194))
    assert box == pytest.approx((0.2844, 0.3115, 0.1912, 0.1947))


def test_every_profile_diameter_keeps_its_witnesses_inside_the_detail_fence() -> None:
    """A diameter on the 1:1 profile whose part lies inside detail A must
    stand its line on that part, inside the fence: its witnesses run from the
    part to the line and 1 mm past it, and the build's fence gate fails any
    that leaves the circle (c486b6e1: NeckDia's line at x 0.2945, ahead of
    the neck's front shoulder, ran both witnesses out through the fence)."""
    center_x = drawing._sheet_x(spec.HEAD_CENTER_Z)
    reach = drawing.DETAIL_RADIUS_MM / 1000.0 + drawing.FENCE_TOL_M
    half = {"HeadDia": spec.HEAD_DIA / 2000.0, "NeckDia": spec.NECK_DIA / 2000.0}
    for name, (x, _) in drawing.DIAMETER_POSITIONS.items():
        far = math.hypot(abs(x - center_x) + WITNESS_OVERSHOOT_M, half[name])
        assert far <= reach, f"{name} witnesses leave the fence ({far * 1000:.2f} mm)"


def test_no_profile_placement_clears_both_the_fence_and_the_collar_pin_witness() -> None:
    """Why the neck left the profile: the fence wants its line at x >= 0.300,
    and the audit box (11.5 mm right of the line) must end short of the
    collar-pin station's head-rear-face witness, which wants x < 0.296."""
    center_x = drawing._sheet_x(spec.HEAD_CENTER_Z)
    reach = drawing.DETAIL_RADIUS_MM / 1000.0 + drawing.FENCE_TOL_M
    half = spec.NECK_DIA / 2000.0
    fence_min_x = center_x - (reach**2 - half**2) ** 0.5 + WITNESS_OVERSHOOT_M
    witness_x = drawing._sheet_x(spec.HEAD_REAR_Z)
    witness_max_x = witness_x - drawing.NECK_DIA_TEXT_BOX_FROM_POSITION[1]
    assert fence_min_x > witness_max_x
    assert "NeckDia" not in drawing.DIAMETER_POSITIONS


def test_neck_diameter_is_dimensioned_on_the_neck_inside_detail_a() -> None:
    """Detail A (2:1) holds the neck from the fence to the head rear face.
    The line stands on that stretch, fence side of the end-on circle its
    witnesses start from (Front plane, model z 0), with both witnesses and
    their overshoot inside the crop circle."""
    x, y = drawing.DETAIL_KEEP["NeckDia"]
    assert (x, y) == drawing.NECK_DIA_XY
    cx, cy = drawing.DETAIL_CENTER
    radius = drawing.DETAIL_CROP_RADIUS
    half = drawing.DETAIL_RATIO * spec.NECK_DIA / 2000.0
    # The head centre sits at the detail's centre.
    assert drawing._detail_x(spec.HEAD_CENTER_Z) == pytest.approx(cx)
    head_rear_x = drawing._detail_x(spec.HEAD_REAR_Z)
    neck_sketch_x = drawing._detail_x(0.0)
    assert neck_sketch_x < head_rear_x
    # On the neck, fence side of its end-on circle, with room for the arrows.
    assert x < neck_sketch_x - 0.005
    assert (cx - x) ** 2 + half**2 < radius**2
    # Both witnesses and their overshoot inside the circle, 1 mm to spare.
    far = math.hypot(cx - x + WITNESS_OVERSHOOT_M, half)
    assert far <= radius - 0.001
    # In profile terms the line stands on the neck, inside the 1:1 fence.
    profile_x = drawing._sheet_x(spec.HEAD_CENTER_Z) + (x - cx) / drawing.DETAIL_RATIO
    assert drawing._sheet_x(spec.NECK_END_Z) < profile_x < drawing._sheet_x(spec.HEAD_REAR_Z)
    assert cy + half < y


def test_neck_diameter_text_rides_clear_of_detail_a_and_its_callouts() -> None:
    """The neck's text hangs above-left of the crop circle like the detail's
    other callouts: its audit box stays above the head's top edge, left of
    the SR10.9 leader (which leaves the head's top front corner) and inside
    the sheet border, and the rendered text, left of its line, clears the
    circle.  The collar-pin station witness (stacktop-dbe47ae3) is on the
    profile, not here."""
    xy = drawing.DETAIL_KEEP["NeckDia"]
    left, right, bottom, top = _neck_text_box(xy)
    cx, cy = drawing.DETAIL_CENTER
    radius = drawing.DETAIL_CROP_RADIUS
    head_top = cy + drawing.DETAIL_RATIO * spec.HEAD_DIA / 2000.0
    assert bottom > head_top + 0.003
    assert right < drawing._detail_x(spec.HEAD_FRONT_Z) - 0.010
    # Inner border at y 266.75 mm on this ASME B sheet (a1a694a6 render).
    assert top < 0.265
    # Rendered text: left of its line, ending ~1.3 mm short of it, in the rows
    # the a1a694a6 profile showed (1.9 mm below to 2.0 mm above the position).
    glyph_right, glyph_bottom = xy[0] - 0.0013, xy[1] - 0.0019
    assert math.hypot(cx - glyph_right, glyph_bottom - cy) > radius + 0.002
    # The line leaves the circle square: at its x the circle's top is below
    # the text row, so the jog to the text sits outside the crop.
    circle_top = cy + (radius**2 - (cx - xy[0]) ** 2) ** 0.5
    assert xy[1] - 0.003 > circle_top + 0.002
    # The detail's own callouts sit right of and below the neck text.
    for name in ("HeadCapR", "CrossHoleDia"):
        assert drawing.DETAIL_KEEP[name][0] > right + 0.030
    for name in ("HeadLen", "HeadCapSagDim"):
        assert drawing.DETAIL_KEEP[name][1] < bottom - 0.030


# ---------------------------------------------------------------------------
# Detail A is a cropped 2:1 MODEL view.  On this arbor's native detail view no
# dimension could be moved in under any variant tried (neckbisect-ecef,
# neckref-84e5, and leaf 20260926T141154Z-1-b0f89771, which failed "NeckDia:
# native dimension did not move into target view" on f0faedc51).


def _detail_sheet_point(z_mm: float, r_mm: float) -> tuple[float, float]:
    """Sheet position of the model point at axial station ``z_mm``, ``r_mm``
    off the axis (upwards), inside detail A."""
    return (
        drawing._detail_x(z_mm),
        drawing.DETAIL_CENTER[1] + drawing.DETAIL_RATIO * r_mm / 1000.0,
    )


def test_detail_a_crop_circle_holds_the_neck_and_every_head_reference() -> None:
    """A cropped view drops a dimension whose reference lies outside the crop
    (tipslot-2762), so the crop circle, the 15 mm fence at 2:1 round the head
    centre, holds both ends of the neck's end-on Front-plane circle and every
    head point the detail's dimensions measure, with 2 mm to spare."""
    assert drawing.DETAIL_CROP_RADIUS == pytest.approx(
        drawing.DETAIL_RATIO * drawing.DETAIL_RADIUS_MM / 1000.0
    )
    assert drawing.DETAIL_CROP_RADIUS == pytest.approx(0.030)
    apex_z = spec.HEAD_FRONT_Z - spec.HEAD_CAP_SAG
    references = {
        # NeckDia: both ends of the Front-plane circle (model z 0).
        "neck edge upper": (0.0, spec.NECK_DIA / 2.0),
        "neck edge lower": (0.0, -spec.NECK_DIA / 2.0),
        # HeadLen: the Ø15 cylinder's two faces, at the rim.
        "head front rim": (spec.HEAD_FRONT_Z, spec.HEAD_DIA / 2.0),
        "head rear rim": (spec.HEAD_REAR_Z, -spec.HEAD_DIA / 2.0),
        # HeadCapR / HeadCapSagDim: the crown's arc from rim to apex.
        "crown apex": (apex_z, 0.0),
        # CrossHoleDia: the true-circle hole at the head centre.
        "cross-hole edge": (
            spec.HEAD_CENTER_Z - spec.CROSS_HOLE_DIA / 2.0,
            spec.CROSS_HOLE_DIA / 2.0,
        ),
    }
    for name, (z, r) in references.items():
        point = _detail_sheet_point(z, r)
        reach = math.dist(point, drawing.DETAIL_CENTER)
        assert reach <= drawing.DETAIL_CROP_RADIUS - 0.002, (name, reach)
    # The crop shows the neck between the fence and the head rear face.
    fence_x = drawing.DETAIL_CENTER[0] - drawing.DETAIL_CROP_RADIUS
    assert fence_x < _detail_sheet_point(0.0, 0.0)[0]


def test_detail_a_imports_its_dimensions_by_feature_before_any_other_view() -> None:
    """Detail A takes all six of its dimensions by targeted import, from the
    features that own them, before the donor's whole-model import can take
    NeckDia or CrossHoleDia (a dimension on the sheet is not imported again,
    memory model-annotations-import-once)."""
    import _drawing_dimension_import

    assert set(drawing.DETAIL_KEEP) == {
        "HeadLen",
        "HeadCapR",
        "HeadCapSagDim",
        "CrossHoleDia",
        "CrossHoleFromHeadRear",
        "NeckDia",
    }
    owners = _drawing_dimension_import._features_owning(
        spec.DRAWING_DIMENSIONS, drawing.DETAIL_KEEP, view_label="detail A"
    )
    assert set(owners) == {
        "CrossHoleProfile",
        "CrossHoleStationReference",
        "FrontCapProfile",
        "Head",
        "NeckProfile",
    }
    # The station's owner is a part-hidden reference sketch, so the import is
    # the per-view-showing one (_drawing_hidden_sketches).
    assert set(owners) & set(spec.REFERENCE_SKETCHES) == {"CrossHoleStationReference"}


def test_no_dimension_is_dragged_into_a_detail_view() -> None:
    """DragModelDimension into this arbor's detail view is dead under every
    variant tried, so the script builds no native detail and its one drag
    helper only ever moves the donor's diameters onto the 1:1 profile."""
    assert set(drawing.DIAMETER_POSITIONS) == set(drawing.DONOR_KEEP) == {"HeadDia"}


def test_detail_a_label_and_letter_read_like_the_native_detail() -> None:
    """A model view has no native label, so the view owns a note in the
    native label's words, centred under its crop circle; the profile's mark
    carries the letter where the native detail put it (pc-p1 render)."""
    assert drawing.DETAIL_LABEL_TEXT == "DETAIL A\nSCALE 2 : 1"
    assert drawing.DETAIL_LETTER == "A"
    cx, cy = drawing.DETAIL_CENTER
    label_x, label_top = drawing.DETAIL_LABEL_XY
    assert label_x == cx
    # Below the crop circle, and below the HeadLen text that rides its edge.
    assert label_top < cy - drawing.DETAIL_CROP_RADIUS - 0.010
    assert drawing.DETAIL_KEEP["HeadLen"][1] - 0.002 - label_top >= 0.004
    # Two text lines (about 12 mm) stay above the profile's bond-zone callout
    # row and the shaft's top edge.
    shaft_top = drawing.PRINCIPAL_CENTER[1] + spec.SHAFT_DIA / 2000.0
    assert label_top - 0.012 > shaft_top + 0.005
    # The letter rides the axis right of the mark circle, clear of the axis
    # end, the Ø15 witnesses' overshoot and the Ø15 text row, inside the sheet.
    fence_x = drawing._sheet_x(spec.HEAD_CENTER_Z)
    letter_x = fence_x + drawing.DETAIL_LETTER_OFFSET[0]
    letter_y = drawing.PRINCIPAL_CENTER[1] + drawing.DETAIL_LETTER_OFFSET[1]
    letter_half = 0.002
    assert letter_x - letter_half > fence_x + drawing.DETAIL_RADIUS_MM / 1000.0 + 0.002
    axis_end = drawing._sheet_x(
        spec.HEAD_FRONT_Z - spec.HEAD_CAP_SAG - drawing.AXIS_OVERSHOOT_MM
    )
    assert letter_x - letter_half > axis_end + 0.003
    head_dia_x, head_dia_y = drawing.DIAMETER_POSITIONS["HeadDia"]
    assert letter_x - letter_half > head_dia_x + WITNESS_OVERSHOOT_M + 0.003
    assert letter_y + 0.003 < head_dia_y - 0.010
    assert letter_x + letter_half < 0.410


def test_detail_a_fence_gate_judges_every_detail_dimension_on_its_crop() -> None:
    """The detail's own gate: a diameter across the axis keeps both witnesses
    inside the crop circle, a station along the axis may drop its witnesses
    out to its text, and a dimension line may leave for its text."""
    from _layout_geometry import Segment

    cx, cy = drawing.DETAIL_CENTER
    radius = drawing.DETAIL_CROP_RADIUS
    fence = {"center": (cx, cy), "radius": radius, "axis": (-1.0, 0.0)}
    x, text_y = drawing.DETAIL_KEEP["NeckDia"]
    upper, lower = (
        _detail_sheet_point(0.0, s * spec.NECK_DIA / 2.0)[1] for s in (1, -1)
    )
    start = drawing._detail_x(0.0) - 0.0015
    neck = _fence_dim(
        "NeckDia",
        Segment(start, upper, x - WITNESS_OVERSHOOT_M, upper),
        Segment(start, lower, x - WITNESS_OVERSHOOT_M, lower),
        Segment(x, upper, x, text_y),  # the line, up out of the circle
    )
    neck_arrows = {"NeckDia": ((x, upper), (0.0, -1.0))}
    drawing._assert_witnesses_clear_of_detail_fence([neck], arrows=neck_arrows, **fence)

    front, rear = (
        drawing._detail_x(spec.HEAD_FRONT_Z),
        drawing._detail_x(spec.HEAD_REAR_Z),
    )
    rim = _detail_sheet_point(spec.HEAD_FRONT_Z, -spec.HEAD_DIA / 2.0)[1]
    head_len_y = drawing.DETAIL_KEEP["HeadLen"][1]
    station = _fence_dim(
        "HeadLen",
        Segment(front, rim, front, head_len_y - 0.001),
        Segment(rear, rim, rear, head_len_y - 0.001),
        Segment(rear, head_len_y, front, head_len_y),
    )
    station_arrows = {"HeadLen": ((rear, head_len_y), (1.0, 0.0))}
    drawing._assert_witnesses_clear_of_detail_fence(
        [station], arrows=station_arrows, **fence
    )

    # f0faedc51's neck line on the 1:1 profile, replayed at 2:1: the line
    # ahead of the neck runs both witnesses out through the circle.
    outside = cx - radius - 0.004
    stray = _fence_dim(
        "NeckDia",
        Segment(start, upper, outside - WITNESS_OVERSHOOT_M, upper),
        Segment(start, lower, outside - WITNESS_OVERSHOOT_M, lower),
        Segment(outside, upper, outside, text_y),
    )
    with pytest.raises(RuntimeError, match="NeckDia' extension-line"):
        drawing._assert_witnesses_clear_of_detail_fence(
            [stray], arrows={"NeckDia": ((outside, upper), (0.0, -1.0))}, **fence
        )


# --- seat fakes: the cropped view, the profile mark and the notes -----------


def test_note_read_back_tolerates_how_a_multi_line_note_returns() -> None:
    """How INote.GetText returns a multi-line note's later lines is unread on
    a seat, so the two-line label is recognised by its first line; the
    one-line letter must read back whole."""
    label = drawing.DETAIL_LABEL_TEXT
    for found in ("DETAIL A SCALE 2 : 1", "DETAIL A"):
        assert drawing._is_note_text(found, label)
    crlf = drawing._plain_text("DETAIL A" + chr(13) + chr(10) + "SCALE 2 : 1")
    assert drawing._is_note_text(crlf, label)
    assert not drawing._is_note_text("SCALE 2 : 1", label)
    assert drawing._is_note_text("A", drawing.DETAIL_LETTER)
    assert not drawing._is_note_text("A B", drawing.DETAIL_LETTER)


def test_sr_leader_aims_at_the_crown_arc_not_its_corner() -> None:
    """pc-r8 eye pass: from (0.195, 0.262) the SR10.9 arrow met the crown at
    its top corner, where the arc meets the head's flat, 38 degrees off the
    axis at the text's centre but 43 as rendered (SolidWorks leads from the
    text's near end).  The text now aims well inside the arc's half angle,
    with more than that offset to spare."""
    cx, cy = drawing.DETAIL_CENTER
    centre_x = drawing._detail_x(spec.HEAD_FRONT_Z) - (
        drawing.DETAIL_RATIO * (spec.HEAD_CAP_R - spec.HEAD_CAP_SAG) / 1000.0
    )
    half_angle = math.degrees(math.asin(spec.HEAD_DIA / 2.0 / spec.HEAD_CAP_R))
    x, y = drawing.DETAIL_KEEP["HeadCapR"]
    aim = math.degrees(math.atan2(y - cy, x - centre_x))
    assert 0.0 < aim < half_angle - 15.0, (aim, half_angle)
    # Left of the cross-hole callout's text, so its leader cannot cross it.
    assert x < drawing.DETAIL_KEEP["CrossHoleDia"][0] - 0.030


# --- journal Ra lands: resolved on the model, never hit-tested --------------


class _Cylinder:
    """ISurface of an axial cylinder: identity, CylinderParams (metres)."""

    Identity = 4002  # swSurfaceTypes_e.CYLINDER_TYPE

    def __init__(self, dia_mm: float) -> None:
        self.CylinderParams = (0.0, 0.0, 0.0, 0.0, 0.0, 1.0, dia_mm / 2000.0)


class _ShaftFace:
    """IFace2 of one axial zone of a cylinder, z0..z1 mm along the axis."""

    def __init__(self, dia_mm: float, z0: float, z1: float) -> None:
        self.surface = _Cylinder(dia_mm)
        r = dia_mm / 2000.0
        self.box = (-r, -r, z0 / 1000.0, r, r, z1 / 1000.0)
        self.next: _ShaftFace | None = None

    def GetSurface(self):  # noqa: N802 - the COM member name
        return self.surface

    def GetBox(self):  # noqa: N802
        return self.box

    def GetNextFace(self):  # noqa: N802
        return self.next


class _ArborPart:
    """IPartDoc of one body whose face walk visits ``faces`` in order."""

    def __init__(self, faces: list[_ShaftFace]) -> None:
        for face, following in zip(faces, [*faces[1:], None]):
            face.next = following
        self.first = faces[0] if faces else None

    def GetBodies2(self, body_type, visible_only):  # noqa: N802
        return [SimpleNamespace(GetFirstFace=lambda: self.first)]


class _Silhouette:
    """ISilhouetteEdge: its face and its model-space ends (metres)."""

    def __init__(self, face: _ShaftFace, side: float) -> None:
        self.face = face
        y = side * face.surface.CylinderParams[6]
        self.ends = ((0.0, y, face.box[2]), (0.0, y, face.box[5]))

    def GetFace(self):  # noqa: N802
        return self.face

    def GetStartPoint(self):  # noqa: N802
        return SimpleNamespace(ArrayData=self.ends[0])

    def GetEndPoint(self):  # noqa: N802
        return SimpleNamespace(ArrayData=self.ends[1])


class _ProfileView:
    """The 1:1 profile: model z runs leftwards along sheet x, model y up."""

    def __init__(
        self, silhouettes: list[_Silhouette], part: _ArborPart | None = None
    ) -> None:
        self.silhouettes = silhouettes
        self.ReferencedDocument = part
        self.sweeps: list[int] = []

    def GetVisibleComponents(self):  # noqa: N802
        return ["dt-pinion-arbor-1"]

    def GetVisibleEntities2(self, component, kind):  # noqa: N802
        self.sweeps.append(kind)
        return list(self.silhouettes) if kind == 4 else []

    @staticmethod
    def sheet(xyz) -> tuple[float, float]:
        return (0.30 - xyz[2], 0.17 + xyz[1])


def test_two_different_lines_of_one_face_through_the_point_are_refused(monkeypatch) -> None:
    import _drawing_edges

    face = _ShaftFace(spec.SHAFT_DIA, 0.0, 20.0)
    lower = _Silhouette(face, -1.0)
    # A shorter segment on the same line: not a twin, so not the same line.
    stub = _Silhouette(face, -1.0)
    stub.ends = (stub.ends[0], (0.0, stub.ends[1][1], 0.015))
    view = _ProfileView([lower, stub])
    monkeypatch.setattr(
        _drawing_edges,
        "model_points_in_view",
        lambda adapter, v, points, *, label, names=None: [v.sheet(p) for p in points],
    )
    spec_face = spec.SURFACE_FINISHES[0].face.__class__(spec.SHAFT_DIA, contains_z_mm=10.0)
    with pytest.raises(RuntimeError, match=r"2 silhouettes of land's face"):
        _drawing_edges.face_silhouettes_through(
            SimpleNamespace(), view, {"land": (spec_face, view.sheet((0.0, -spec.SHAFT_DIA / 2000.0, 0.010)))},
            label="land",
        )


def test_cross_hole_station_text_clears_the_shared_rear_face_witness() -> None:
    """r2 of #1685: at x 0.1425 the (5.75) text ran 1.8 mm past the head rear
    face, where the 11.5's witness drops (text-on-line, blocking)."""
    rear_face = drawing._detail_x(spec.HEAD_REAR_Z)
    assert drawing.DETAIL_REAR_FACE_X == pytest.approx(rear_face)
    x, _y = drawing.DETAIL_KEEP["CrossHoleFromHeadRear"]
    assert rear_face - (x + drawing.CROSS_HOLE_STATION_TEXT_RIGHT) >= 0.002


def test_detail_a_uses_deterministic_break_crop_not_random_jagged_outline() -> None:
    """#2715/#3400: SolidWorks' jagged Crop2 outline randomises its polyline
    on every build, breaking PDF ink determinism and machinist-review caching.
    Detail A must use CropViewJaggedOutline=False with a fixed deterministic
    break polyline spanning the cut neck edges and clearing NeckDia."""
    import inspect

    assert not hasattr(drawing, "DETAIL_BREAK_INTENSITY")
    source = inspect.getsource(drawing._cropped_head_view)
    assert "view.Crop2(False, True, 0)" in source
    assert "Crop2(True," not in source

    points = drawing._detail_break_points(drawing.DETAIL_CENTER)
    assert len(points) == drawing.DETAIL_BREAK_SEGMENTS + 1
    assert points == drawing._detail_break_points(drawing.DETAIL_CENTER)
    cy = drawing.DETAIL_CENTER[1]
    neck_half = drawing.DETAIL_RATIO * spec.NECK_DIA / 2000.0
    # Endpoints land on the cut bottom and top neck edges at the crop left edge.
    assert points[0] == pytest.approx((drawing.DETAIL_BREAK_X, cy - neck_half))
    assert points[-1] == pytest.approx((drawing.DETAIL_BREAK_X, cy + neck_half))
    # Every vertex stays inside the crop rectangle (>= break_x), right of the
    # neck step (so it cuts the cylindrical neck), and left of NeckDia's
    # witness overshoot so the break never touches the dimension.
    neck_end_x = drawing._detail_x(spec.NECK_END_Z)
    neck_dia_witness_left = drawing.NECK_DIA_XY[0] - WITNESS_OVERSHOOT_M
    xs = [x for x, _ in points]
    assert min(xs) == pytest.approx(drawing.DETAIL_BREAK_X)
    assert min(xs) > neck_end_x + 0.002
    assert max(xs) < neck_dia_witness_left - 0.0005
    # Strictly monotone in y so the break never self-intersects.
    ys = [y for _, y in points]
    assert ys == sorted(ys) and len(set(ys)) == len(ys)

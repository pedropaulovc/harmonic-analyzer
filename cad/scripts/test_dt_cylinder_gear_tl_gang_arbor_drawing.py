"""Offline contracts for the cylinder gears' gang arbor (MHA-DT-12-TL-04)."""

from __future__ import annotations

import math
import sys
import tomllib

import pytest

import _buildgraph as bg
import _config
import build_dt_cylinder_gear_tl_gang_arbor as part
import draw_dt_cylinder_gear_tl_gang_arbor as drawing
import dt_cone_gear_tl_arbor_assembly_spec as kit_assembly
import dt_cone_gear_tl_keyed_arbor_spec as kit
import dt_cylinder_gear_spec as gear
import dt_cylinder_gear_tl_gang_arbor_spec as spec
from _arbor_groove_detail import GROOVE_NAMES
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _machinist_review_mode import MachinistReviewMode
from _paths import CAD_ROOT
from _printed_tolerance import printed_band_mm

INCH = 25.4
XX = printed_band_mm(2, unit="in")
XXX = printed_band_mm(3, unit="in")
STEM = "dt_cylinder_gear_tl_gang_arbor"


def _toml(relative: str) -> dict:
    return tomllib.loads((CAD_ROOT / relative).read_text(encoding="utf-8"))


def test_registry_row_is_standalone_tooling_in_inch() -> None:
    """A shop tool with no kit assembly (owner ruling 2026-11-17, #2885)."""
    row = _config.parts(spec.PART_NAME)
    assert row["number"] == spec.PART_NUMBER == "MHA-DT-12-TL-04"
    assert row["title"] == "Cylinder Gear Gang Arbor"
    assert row["drawing_unit"] == "in"
    assert int(row["quantity"]) == 1
    assert "Owner ruling 2026-12-02 (Q24 b)" in spec.__doc__
    entry = DRAWINGS_BY_NAME[STEM]
    assert entry.artifact_stem == spec.PART_NAME == part.PART_NAME
    assert entry.layout is DrawingLayout.LANDSCAPE
    assert entry.source_kind == "part"
    assert drawing.MACHINIST_REVIEW is MachinistReviewMode.ENFORCE
    assert "draw_dt_cylinder_gear_tl_gang_arbor.py" in PRECISION_MIGRATED_DRAWINGS
    assert bg.is_shop_fixture(STEM)
    assert STEM in bg.part_stems()
    for assembly in bg.ASSEMBLY_ORDER:
        assert STEM not in bg.references_of(assembly), assembly


def test_the_shop_records_name_the_arbor() -> None:
    shop = _toml("process/shop/dt.toml")["tools"]["dt-cylinder-gear-gang-arbor"]
    assert spec.PART_NUMBER in shop["description"]
    assert spec.COLLAR_NUMBER in shop["description"]
    assert spec.NUT_NUMBER in shop["description"]
    fixture = _toml("config/shop-equipment/fixtures.toml")["fixtures"][
        "dt-cylinder-gear-gang-arbor"
    ]
    assert (fixture["kind"], fixture["status"], fixture["supply"]) == (
        "fixture",
        "to_make",
        "shop_made",
    )


def test_it_carries_two_gangs_of_ten_cylinder_gears() -> None:
    assert spec.SET_SIZE == 20 and spec.GANG == 10 and spec.LOADS == 2
    assert spec.BORE_MIN_MM == pytest.approx(0.3760 * INCH)
    assert spec.BORE_MAX_MM == pytest.approx(0.3765 * INCH)
    assert spec.STACK_MIN_MM == pytest.approx(2.990 * INCH)
    assert spec.STACK_MAX_MM == pytest.approx(3.010 * INCH)
    assert spec.SEAT_MATES_TEXT == "CYLINDER GEAR MHA-DT-12"


def test_the_seat_fits_every_bore_inside_the_tir_share() -> None:
    """Rule 4, form 2: .000-.001 in each bore, at most two thirds of the
    gears' .002 tooth TIR; the mount reading takes the rest."""
    assert spec.SEAT_DIA == pytest.approx(0.376 * INCH)
    assert spec.SEAT_DIA_MIN == pytest.approx(0.3755 * INCH)
    assert spec.SEAT_CLEARANCE_MM == pytest.approx((0.0, 0.001 * INCH))
    assert spec.SEAT_CLEARANCE_TEXT == ".000-.001"
    assert spec.TOOTH_RUNOUT_TIR_MM == pytest.approx(0.002 * INCH)
    assert spec.SEAT_PLAY_TIR_MM + spec.MOUNT_RUNOUT_READING_MM <= (
        spec.TOOTH_RUNOUT_TIR_MM + 1e-9
    )
    assert spec.DRAWING_PRECISION_BY_NAME["SeatDia"] == 3
    assert model_toleranced_dimensions(part) == {}


def test_the_kit_collar_and_nut_fit_as_on_the_keyed_arbor() -> None:
    assert spec.PILOT_DIA == kit.PILOT_DIA
    assert spec.THREAD == kit.THREAD and spec.RELIEF_DIA == kit.RELIEF_DIA
    assert spec.TAIL_CENTRE_DIA == kit.TAIL_CENTRE_DIA
    assert spec.COLLAR_MEMBER == "C175" and spec.COLLAR_DIA == pytest.approx(1.75 * INCH)
    assert spec.COLLAR_BORE - (spec.PILOT_DIA + XXX) > 0.0
    driver = _toml("config/shop-equipment/tools-hand.toml")["tools"][
        "torque-driver-real-avid-smart-torq"
    ]
    assert "1 in-lb steps" in driver["name"]
    low, high = driver["range_in_lb"]
    assert spec.NUT_TORQUE_IN_LB == 33 and isinstance(spec.NUT_TORQUE_IN_LB, int)
    assert low <= spec.NUT_TORQUE_IN_LB <= high
    assert spec.NUT_TORQUE_IN_LB > kit_assembly.NUT_TORQUE_IN_LB
    assert spec.NUT_FACTOR == kit_assembly.NUT_FACTOR
    assert spec.YIELD_1018_CD_PSI == kit_assembly.YIELD_1018_CD_PSI
    assert spec.RELIEF_STRESS_PSI < 0.6 * spec.YIELD_1018_CD_PSI


def test_the_stack_clears_seat_end_pilot_and_thread() -> None:
    assert spec.SEAT_END_COLLAR_AIR_MIN >= 0.001 * INCH
    assert spec.INSIDE_CORNER_R_MAX == pytest.approx(0.040 * INCH)
    assert spec.PILOT_ENGAGEMENT_MIN >= 0.10 * INCH - 1e-9
    assert spec.NUT_THREAD_MARGIN > 0.0
    assert spec.THREAD_PAST_NUT_MIN >= 1.5 * spec.THREAD_PITCH
    assert spec.LAST_BLANK_ENGAGEMENT_MIN >= spec.THICKNESS_MIN_MM / 2.0
    assert spec.ROOT_AIR >= spec.AIR_MIN


def test_the_jaws_clear_the_notch_saw_and_the_cutter() -> None:
    saw = _toml("config/shop-equipment/tools-cutting.toml")["tools"]["cylinder-notch-saw"]
    assert "2-3/4 x .014" in saw["name"]
    assert spec.NOTCH_SAW_RADIUS == pytest.approx(2.75 / 2.0 * INCH)
    assert spec.NOTCH_SAW_RADIUS > spec.CUTTER_RADIUS_48DP
    assert spec.CHUCK_STANDOFF_SET == pytest.approx(1.48 * INCH)
    assert spec.SHOULDER_Z - XX - spec.CHUCK_STANDOFF_SET >= spec.CHUCK_GRIP_MIN - 1e-9


def test_the_cut_load_matches_the_shop_setting_and_bends_the_gang_little() -> None:
    setting = _toml("process/shop/dt.toml")["settings"]["gear-cutter-48dp-c360-gang"]
    assert setting["rpm"] == spec.CUTTER_RPM
    assert setting["feed"] == f"{spec.CUTTER_FEED_IN_MIN:g} in/min"
    assert spec.CUTTER_FEED_IN_MIN / (spec.CUTTER_RPM * spec.CUTTER_TEETH) >= 0.001
    assert spec.RIMS_ENGAGED_MAX == 3
    assert spec.PEAK_LOAD_LBF == pytest.approx(21.5, abs=0.5)
    assert len(spec.RIM_DEFLECTION_IN) == spec.GANG
    assert spec.DEFLECTION_MAX_IN < 0.001
    assert spec.DEFLECTION_SPREAD_IN <= spec.PLUNGE_BAND_IN / 2.0
    assert spec.SHOULDER_FRICTION_TORQUE_IN_LB >= spec.PEAK_CUT_TORQUE_IN_LB
    assert spec.PLUNGE_BAND_IN == pytest.approx(0.002)
    assert gear.TEETH == 120


def test_the_stations_and_volume_close_on_the_sections() -> None:
    lengths = [
        (spec.GRIP_DIA, spec.SHOULDER_Z),
        (spec.SEAT_DIA, spec.SEAT_LENGTH),
        (spec.PILOT_DIA, spec.PILOT_END - spec.SEAT_LENGTH),
        (spec.RELIEF_DIA, spec.RELIEF_END - spec.PILOT_END),
        (spec.THREAD_MAJOR, spec.ARBOR_END - spec.RELIEF_END),
    ]
    assert sum(length for _dia, length in lengths) == pytest.approx(spec.OVERALL_LENGTH)
    assert spec.OVERALL_LENGTH == pytest.approx(5.95 * INCH)
    turned = sum(math.pi / 4.0 * dia**2 * length for dia, length in lengths)
    assert spec.TURNED_VOLUME == pytest.approx(turned, rel=1e-9)
    assert 0.0 < spec.FINISHED_VOLUME < spec.TURNED_VOLUME
    assert {name for name, *_rest in spec.SECTIONS} == set(spec.SECTION_DIMENSIONS)


def test_every_printed_length_is_a_baseline_from_the_grip_end() -> None:
    """Rule 10/11: one datum, the grip's end face; the overall (the tail
    centre sketch's) ties the thread's end; the thread's own length is off
    the sheet."""
    printed = {
        name
        for names in spec.DRAWING_DIMENSIONS.values()
        for name in names
        if name in spec.LENGTH_DRIVES or name == "CentreOverall"
    }
    assert printed == {*spec.SHEET_LENGTHS, "CentreOverall"}
    assert "ThreadLength" not in printed
    stations = {
        "Shoulder": spec.SHOULDER_Z,
        "SeatEnd": spec.SEAT_END_Z,
        "PilotEnd": spec.PILOT_END_Z,
        "ReliefEnd": spec.RELIEF_END_Z,
        "CentreOverall": spec.OVERALL_LENGTH,
    }
    for name, value in stations.items():
        assert spec.DRAWING_VALUES_BY_NAME[name] == pytest.approx(value), name
        a, b, _tier = drawing.LENGTH_SPANS_Z[name]
        assert a == 0.0 and b == pytest.approx(value), name


def test_every_marked_dimension_is_placed_with_places_and_value() -> None:
    marked = {name for names in spec.DRAWING_DIMENSIONS.values() for name in names}
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked
    assert set(spec.DRAWING_VALUES_BY_NAME) == marked
    assert set(spec.CALLOUTS_BELOW) <= marked
    assert set(spec.DIMENSION_TEXT) <= marked
    placed = {*drawing.DIA_TEXT, *drawing.LENGTH_SPANS_Z, *GROOVE_NAMES}
    assert placed == marked
    assert spec.SHEET_NOTES.startswith(f"{spec.SEAT_NOTE_NUMBER}. SEAT:")
    for callout in spec.CALLOUTS_BELOW.values():
        assert len(callout.splitlines()) <= 2
    assert drawing.DETAIL.span_z == spec.DETAIL_SPAN_Z


def test_the_cli_takes_its_own_stem(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["draw", spec.PART_NAME])
    assert drawing._parse_args().part == spec.PART_NAME
    monkeypatch.setattr(sys, "argv", ["draw", "dt-cylinder-gear"])
    with pytest.raises(SystemExit):
        drawing._parse_args()

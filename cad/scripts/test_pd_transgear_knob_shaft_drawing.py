"""Offline contracts; these do not replace the final source-SHA native receipt."""

from __future__ import annotations

import importlib
import itertools
import math
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import _config
import build_pd_transgear_knob_shaft as part
import draw_pd_transgear_knob_shaft as drawing
import pd_paper_drive_assembly_steps as steps
import pd_transgear_knob_bush_geometry as bush
import pd_transgear_knob_shaft_spec as spec
import pd_transgear_knob_thrust_ring_spec as ring
import pd_transgear_thumbnut_spec as thumbnut
from _drawing_contract import (
    PRECISION_MIGRATED_DRAWINGS,
    model_toleranced_dimensions,
)
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_notes import property_link
from _printed_tolerance import printed_band_mm
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN, STACK_NAME
from paper_drive_stock_inspection import span_contact_points_mm, toothspace_gauge_contact_mm
from stock_form_cutter import (
    CutterTemplate,
    StockFormProfile,
    template_for_teeth,
    translation_for_tangent_span,
)
from _test_stubbed_build import offline_adapter, stub_seat


F_MACHINE_Z = -148.1


def test_required_drawing_paths_and_registry() -> None:
    assert drawing.SLDDRW.name == "pd-transgear-knob-shaft.SLDDRW"
    assert drawing.PDF.name == "pd-transgear-knob-shaft.pdf"
    assert drawing.PNG.name == "pd-transgear-knob-shaft_drawing.png"
    assert DRAWINGS_BY_NAME["pd_transgear_knob_shaft"].script == Path(drawing.__file__).resolve()


def test_native_stock_source_is_the_selected_15t_48dp_master() -> None:
    import pd_rack_pinion_spec as disc

    profile = spec.STOCK_PROFILE
    assert spec.TEETH == profile.teeth == disc.MESH_PINION_TEETH == 15
    assert spec.DIAMETRAL_PITCH == disc.DIAMETRAL_PITCH == 48
    assert profile.template == spec.CUTTER_TEMPLATE == template_for_teeth(15, 48, 20)
    assert spec.CUTTER_TEMPLATE == CutterTemplate(14, 48, 20)
    assert profile.template.cutter_number == spec.CUTTER_NUMBER == 7
    assert profile.template.reference_teeth == 14
    assert profile.radial_translation_mm == spec.RADIAL_SETTING == 0.266
    assert profile.blank_radius_mm == spec.OUTSIDE_DIA / 2
    assert spec.OUTSIDE_DIA == 8.97382  # .3533
    assert spec.OUTSIDE_DIA_BAND == (0.0, -0.0381)  # .0000/-.0015, owner C3
    assert spec.CUTTER_DIA == 44.45
    assert spec.CUTTER_ARBOR_BORE == 22.225
    assert spec.CUTTER_SKU == "10-289-487"
    assert part.STOCK_PROFILE is profile
    assert "PROFILE SHIFT" not in drawing.GEAR_DATA_NOTE
    # The inch sheet's gear block carries no mm reference rows.
    assert "mm" not in drawing.GEAR_DATA_NOTE
    assert "CUTTER:  #7, 14-16T" in drawing.GEAR_DATA_NOTE.splitlines()


def test_span_is_actual_finite_contact_and_printed_limits_are_inverted() -> None:
    assert spec.SPAN_TEETH == 2
    assert spec.SPAN_PLACES == 4
    assert spec.SPAN_NOMINAL == pytest.approx(spec.STOCK_PROFILE.tangent_span_mm(2))
    assert spec.SPAN_DEVIATIONS == pytest.approx(
        (spec.SPAN_LIMITS[0] - spec.SPAN_NOMINAL, spec.SPAN_LIMITS[1] - spec.SPAN_NOMINAL)
    )
    for setting, tip in ((p.radial_translation_mm, p.blank_radius_mm) for p in spec.manufactured_profiles()):
        profile = StockFormProfile(spec.TEETH, spec.CUTTER_TEMPLATE, tip, setting)
        assert spec.RADIAL_SETTING_LIMITS[0] <= setting <= spec.RADIAL_SETTING_LIMITS[1]
        actual = profile.tangent_span_mm(2)
        # The mechanics test's convention: the inverted setting limits land
        # on the printed span within the evaluator error plus a few ulps.
        error = 2 * profile.geometry_error_bound_mm + 8.0 * math.ulp(spec.SPAN_NOMINAL)
        assert spec.SPAN_LIMITS[0] - error <= actual <= spec.SPAN_LIMITS[1] + error
        a, b = span_contact_points_mm(profile, 2)
        assert math.dist(a, b) == pytest.approx(actual, abs=1e-10)
    assert spec.SPAN_PREFIX == "SPAN 2 TEETH "
    assert "BISECTOR" not in drawing.TOOTH_EDGE_NOTE  # method, not requirement
    # Rounded limits, not the old provisional setting band, define acceptance.
    lo, hi = spec.RADIAL_SETTING_LIMITS
    assert lo < spec.RADIAL_SETTING < hi
    outside = hi + 0.001
    tip_min = (spec.OUTSIDE_DIA + min(spec.OUTSIDE_DIA_BAND)) / 2
    rejected_span = StockFormProfile(
        spec.TEETH, spec.CUTTER_TEMPLATE, tip_min, outside
    ).tangent_span_mm(2)
    assert rejected_span > spec.SPAN_LIMITS[1]
    with pytest.raises(ValueError):
        translation_for_tangent_span(
            spec.TEETH, spec.CUTTER_TEMPLATE, rejected_span, 2,
            translation_bounds_mm=spec.RADIAL_SETTING_LIMITS,
        )


def test_all_accepted_corners_keep_genuine_finite_ground_tip_in_air() -> None:
    for profile in spec.manufactured_profiles():
        tip = profile.flank_point(profile.template.flank_parameter_max)
        assert math.hypot(*tip) - profile.blank_radius_mm > profile.geometry_error_bound_mm
        assert 2 * profile.root_radius_min_mm >= spec.ROOT_DIA_MIN
        assert profile.root_point(profile.root_half_angle_rad)[0] >= spec.ROOT_DEPTH_X_MIN
    # The finite tip is the translated master's support, not the 14T
    # reference's own tip radius (which this 15T blank already exceeds).
    support = spec.STOCK_PROFILE.support_radius_max_mm
    assert spec.CUTTER_TEMPLATE.tip_radius_mm < spec.STOCK_PROFILE.blank_radius_mm < support
    with pytest.raises(ValueError, match="FINITE cutter support"):
        replace(spec.STOCK_PROFILE, blank_radius_mm=support + 0.001)


def test_front_neck_knurl_stud_and_journal_clear_the_straight_through_cutter() -> None:
    # #2034: straight full-depth gaps through the face, no rear endcut; the
    # cutter runs out over the neck, the knurl and the stud at F and over the
    # journal at the rear (#3902: "stud major .250 clears the 15T root").
    geometry = max(p.geometry_error_bound_mm for p in spec._PROFILE_CORNERS)
    tir = spec.TOOTH_SPACE_RUNOUT_TIR_MM
    assert spec.KNURL_CUTTER_AIR_MIN == pytest.approx(
        (spec.ROOT_DIA_EXACT_MIN - spec.KNURL_DIA_MAX - spec.KNURL_TOTAL_RUNOUT - tir) / 2
        - geometry
    )
    assert spec.STUD_CUTTER_AIR_MIN == pytest.approx(
        (
            spec.ROOT_DIA_EXACT_MIN - max(spec.THREAD_BLANK_LIMITS)
            - spec.shaft_turned_runout_mm() - tir
        ) / 2
        - geometry
    )
    # No air closes on less than the shop's .001 size reading (Codjiflo r1
    # P2 on #3914).
    for air in (spec.KNURL_CUTTER_AIR_MIN, spec.STUD_CUTTER_AIR_MIN, spec.FRONT_NECK_AIR_MIN):
        assert air >= spec.CUTTER_AIR_READING_MIN == pytest.approx(0.001 * spec.MM_PER_IN)
    # Negative control: the former .0025 top of the press leaves .0009.
    source = Path(spec.__file__).read_text(encoding="utf-8")
    current = "KNURL_INTERFERENCE = (0.0254, 0.0508)"
    assert source.count(current) == 1
    with pytest.raises(AssertionError, match="enters the knurl or the stud"):
        exec(  # noqa: S102 - the spec's own source, one constant changed
            compile(source.replace(current, "KNURL_INTERFERENCE = (0.0254, 0.0635)"), spec.__file__, "exec"),
            {"__name__": "_knob_shaft_spec_wider_press"},
        )
    journal_max = spec.JOURNAL_DIA + max(spec.JOURNAL_DIA_BAND)
    assert spec.ROOT_DIA_EXACT_MIN > journal_max + tir
    assert spec.JOURNAL_CUTTER_AIR_MIN == pytest.approx(
        (spec.ROOT_DIA_EXACT_MIN - journal_max - tir) / 2 - geometry
    )
    assert spec.JOURNAL_CUTTER_AIR_MIN > spec.JOURNAL_CUTTER_AIR_FLOOR
    for retired in (
        "FULL_DEPTH", "CUTTER_RUNOUT_MAX", "CUTTER_RUNOUT_END_WORST", "CUTTER_RUNOUT_END_Z",
        "RUNOUT_RISE_WORST", "CUTTER_AXIS_R", "CUTTER_AXIS_Z", "DISC_REAR_FROM_F_WORST",
        "HUB_BORE_FROM_F_WORST", "cutter_runout", "endcut_volume_bounds_mm3",
    ):
        assert not hasattr(spec, retired), retired
    # Negative controls: the knurl's raw crests (~Ø.259 before they are
    # turned to the bore) and a Ø6.7 journal both stand in the cutter's
    # path, so the teeth are cut after the crests are turned.
    raw_crests = 0.259 * spec.MM_PER_IN
    assert spec.ROOT_DIA_EXACT_MIN - raw_crests - spec.KNURL_TOTAL_RUNOUT - tir < 0.0
    assert spec.ROOT_DIA_EXACT_MIN - 6.7 - tir < 0.0


def test_knurl_thread_and_inch_g6_source() -> None:
    # Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35): a straight
    # 40 TPI knurl pressed into the MHA-PD-22 collar's .2510 ream drives the
    # shaft; its crests print REF, made to the measured bore.
    inch = spec.MM_PER_IN
    assert spec.KNURL_DIA == 6.3754 and spec.KNURL_DIA_PLACES == 4  # .2510
    assert spec.KNURL_TPI == 40
    assert spec.KNURL_BLANK_DIA == pytest.approx(0.247 * inch)
    assert spec.KNURL_INTERFERENCE == pytest.approx((0.0010 * inch, 0.0020 * inch))
    assert spec.KNURL_FRONT_FROM_F == pytest.approx(0.09 * inch)
    assert spec.KNURL_LENGTH == pytest.approx(0.060 * inch)
    # The stud's largest 2A blank passes the collar's ream to reach it.
    assert max(spec.THREAD_BLANK_LIMITS) < spec.KNURL_DIA + min(spec.REAM_H7)
    assert spec.JOURNAL_DIA == 6.3246 and spec.JOURNAL_DIA_BAND == (-0.00508, -0.0127)
    # The thread length reads from the relief's shoulder (machinist review r8).
    assert spec.THREAD == "1/4-20"
    assert spec.THREAD_CALLOUT == "1/4-20 UNC\nTHREAD TO RELIEF"
    assert spec.RELIEF_DIA_MAX < spec.THREAD_ROOT_2A_MIN
    assert spec.TIP_CHAMFER_MAX < spec.THREAD_PITCH
    # The 1/4-20 UNC-2A class governs the blank: no separate printed band.
    assert spec.THREAD_BLANK_LIMITS == spec.THREAD_MAJOR_2A
    assert not hasattr(spec, "THREAD_BLANK_DIA_BAND")
    blank_min, blank_max = spec.THREAD_BLANK_LIMITS
    assert blank_min < spec.THREAD_BLANK_DIA < blank_max
    # The chamfer runs to the minor, so its worst depth follows the largest
    # 2A blank.
    assert spec.TIP_CHAMFER_MAX == pytest.approx(
        (spec.THREAD_MAJOR_2A[1] - spec.THREAD_BASIC_MINOR) / 2.0
    )
    assert spec.TIP_CHAMFER_CALLOUT == "CHAMFER 45° TO MINOR"
    assert ring.LENGTH == pytest.approx(0.210 * inch)


def test_single_point_thread_retains_the_functional_relief() -> None:
    # Pedro 2026-11-05: no die-lead requirement, but the thumbnut must cross
    # the relief and the tool must exit below the thread root.
    assert spec.PLAIN_CORE == pytest.approx(0.21 * spec.MM_PER_IN)
    assert spec.RELIEF_WIDTH_MIN == pytest.approx(0.10 * spec.MM_PER_IN)
    assert spec.RELIEF_WIDTH_MIN > 0.0
    assert spec.RELIEF_DIA_MAX < spec.THREAD_ROOT_2A_MIN
    assert spec.RELIEF_DIA_MAX < thumbnut.TAP_MINOR_2B_MIN


def test_the_knurl_wheel_ends_inside_the_relief() -> None:
    # #3902: the 1/2 x 3/16 straight 40 TPI wheel (Travers 30-901-240) set
    # with its rear edge .005 in front of F, inside the shortest neck, rolls
    # the whole band at its longest and ends inside the relief at the thread
    # end's shortest station, .0075 clear (the relief turns away its knurl
    # in front of the band).
    inch = spec.MM_PER_IN
    rear_edge = 0.005 * inch
    front_edge = rear_edge + 0.1875 * inch
    assert rear_edge < spec.FRONT_RELIEF_WIDTH_MIN
    assert front_edge > spec.KNURL_FRONT_FROM_F + spec._KNURL_FRONT_TOL
    margin = spec.PLAIN_CORE - spec._PLAIN_CORE_TOL - front_edge
    assert margin == pytest.approx(0.0075 * inch)
    # Negative control: the 3/8-wide wheel rolls over the thread.
    assert rear_edge + 0.375 * inch > spec.PLAIN_CORE + spec._PLAIN_CORE_TOL


def test_the_stud_neck_is_no_longer_the_weak_section_under_the_tool() -> None:
    # #2419: the relief is the stud's least section while it is threaded.
    # Its least carries at least 1.7x the bending section of the Ø.090 the
    # .XX-row Ø.10 relief allowed.  At .XXX its largest exits .005 under the
    # 1/4-20's root estimate; the .XX row would leave a hair.
    old_least = 0.090 * spec.MM_PER_IN
    assert (spec.RELIEF_DIA_MIN / old_least) ** 3 >= 1.7
    assert spec.RELIEF_DIA_PLACES == 3
    assert spec.RELIEF_DIA_MAX - spec.RELIEF_DIA_MIN == pytest.approx(
        2.0 * printed_band_mm(3, unit=spec.UNIT)
    )
    assert spec.THREAD_ROOT_2A_MIN - spec.RELIEF_DIA_MAX >= 0.005 * spec.MM_PER_IN - 1e-9
    two_place_max = spec.RELIEF_DIA + printed_band_mm(2, unit=spec.UNIT)
    assert spec.THREAD_ROOT_2A_MIN - two_place_max < 0.001 * spec.MM_PER_IN


def test_machine_and_float_stations() -> None:
    # #2425: the journal ends .140 behind the MHA-PD-28 bush's rear face, so
    # the rear face moves forward; F and the pinion stay.  #3902: the stud
    # shortens to the 1/4-20, its tip at .770 from F.
    for local, machine in (
        (spec.TIP_Z, -167.658), (spec.THREAD_END_Z, -153.434),
        (spec.PINION_REAR_Z, -142.2072), (spec.REAR_END_Z, -102.8372),
    ):
        assert F_MACHINE_Z + local == pytest.approx(machine, abs=0.005)
    assert spec.TIP_STATION == pytest.approx(0.770 * spec.MM_PER_IN)
    assert spec.CUP_FACE_STATION == pytest.approx(ring.LENGTH + bush.LENGTH + spec.END_FLOAT)
    assert spec.CUP_FACE_STATION_BAND == pytest.approx(
        ring.LENGTH_TOL + bush.LENGTH_BAND + spec.END_FLOAT_SET_TOL
    )
    assert spec.END_FLOAT > spec.END_FLOAT_SET_TOL
    assert spec.JOURNAL_STANDOUT == pytest.approx(0.140 * spec.MM_PER_IN)
    assert spec.JOURNAL_LENGTH == pytest.approx(
        ring.LENGTH + bush.LENGTH + spec.JOURNAL_STANDOUT
    )
    assert spec.JOURNAL_LENGTH == pytest.approx(1.550 * spec.MM_PER_IN)
    assert spec.OVERALL_LENGTH == pytest.approx(64.8208, abs=0.005)
    assert not hasattr(spec, "JOURNAL_REAR_EXTENSION")


def test_each_chucking_dimensions_from_its_faced_end() -> None:
    # Stud chucking: F, the knurl's front and the thread's end from the tip
    # face at .XXX; rear chucking: the controlled journal, pinion rear face
    # to the rear face, at .XX; the overall a .XX reference.
    assert spec.STUD_STATION_PLACES == 3
    stations = spec.DRAWING_PRECISION["StudProfile"]
    assert stations["TipStation"] == stations["KnurlFromTip"] == stations["ThreadEndFromTip"] == 3
    assert stations["OverallLength"] == 2
    assert spec.DRAWING_PRECISION["JournalProfile"]["JournalLength"] == 2
    assert spec.KNURL_FRONT_FROM_TIP == pytest.approx(0.680 * spec.MM_PER_IN)
    assert spec.THREAD_END_FROM_TIP == pytest.approx(0.560 * spec.MM_PER_IN)
    # Two .XXX stations apart, the F-referenced stations hold the .XX band
    # their stacks charge, never looser.
    xx = printed_band_mm(2, unit=spec.UNIT)
    xxx = printed_band_mm(3, unit=spec.UNIT)
    assert 2.0 * xxx <= xx + 1e-12
    assert spec.KNURL_FRONT_FROM_F_PLACES == spec.PLAIN_CORE_PLACES == spec.TIP_STATION_PLACES == 2
    # The stand-out reads the journal's own ±.01 (and the face width's .001
    # kept as an allowance); behind the bush it adds the ring's and the
    # bush's (.014, what MHA-PD-16's fitted range prints from).
    assert spec._JOURNAL_LENGTH_BAND == pytest.approx(xx + spec.FACE_WIDTH_BAND)
    assert spec._JOURNAL_LENGTH_BAND >= xx
    assert spec.JOURNAL_STANDOUT_BAND == pytest.approx(
        spec._JOURNAL_LENGTH_BAND + ring.LENGTH_TOL + bush.LENGTH_BAND
    )
    assert spec.JOURNAL_STANDOUT_BAND == pytest.approx(0.014 * spec.MM_PER_IN)
    assert "JournalLength" not in drawing.REFERENCE_DIMENSIONS
    assert drawing.REFERENCE_DIMENSIONS["OverallLength"] is False
    # The from-tip dimensions stack outward from the tip's witness line, each
    # starting right of the next one's foot.
    rows = [drawing.SIDE_KEEP[name][1] for name in ("ThreadEndFromTip", "KnurlFromTip", "TipStation")]
    assert rows == sorted(rows, reverse=True)
    assert drawing.F_X < drawing.NECK_X < drawing.KNURL_END_X < drawing.THREAD_END_X < drawing.TIP_X
    # Round 2: each .XXX tip station names what it serves, by its link on the
    # value's line to a note naming the mate whose stack needs .XXX.  Machinist
    # review r1 of #2019 (rule 7): one reason a note, no values in its text.
    # Fit batch r5: the journal's length controls at .XX and the overall is
    # a .XX reference; neither carries words (r3 gated a reason on the
    # overall, r4 its bare third place).
    notes = dict(drawing.NOTE_TEXTS)
    note = notes[drawing.KNURL_LENGTH_NOTE] + notes[drawing.THREAD_NOTE]
    for name, link in (
        ("TipStation", drawing.KNURL_LENGTH_LINK),
        ("KnurlFromTip", drawing.KNURL_LENGTH_LINK),
        ("ThreadEndFromTip", drawing.THREAD_LINK),
    ):
        assert drawing.DIMENSION_SUFFIXES[name] == f" {link}", name
    for value in (spec.TIP_STATION, spec.KNURL_FRONT_FROM_TIP, spec.THREAD_END_FROM_TIP):
        assert spec.inch_text(value, 3) not in drawing.NOTES
    assert notes[drawing.KNURL_LENGTH_NOTE] == (
        f"KNURL LENGTH ENGAGED IN DRIVE COLLAR {spec.DRIVE_COLLAR_NUMBER} BODY."
    )
    assert "FULL THREAD" in notes[drawing.THREAD_NOTE]
    cup = _config.parts("pd-transgear-knob-cup")["number"]
    for name in ("OverallLength", "JournalLength"):
        assert name not in drawing.DIMENSION_SUFFIXES
        assert name not in drawing.DIMENSION_CALLOUTS_BELOW
        assert name not in drawing.DIMENSION_CALLOUTS_ABOVE
    assert spec.inch_text(spec.OVERALL_LENGTH, 2) == "2.55"
    assert spec.inch_text(spec.JOURNAL_LENGTH, 2) == "1.55"
    assert spec.JOURNAL_LENGTH == pytest.approx(1.55 * spec.MM_PER_IN)
    assert "2.55" not in drawing.NOTES and cup not in drawing.NOTES
    # The cup's least facing stays positive on the journal's two-place band.
    import pd_transgear_knob_cup_spec as cup_spec

    assert min(cup_spec.FACING_REMOVAL) >= 0.0
    for key in ("pd-transgear-drive-collar", "pd-transgear-thumbnut"):
        assert _config.parts(key)["number"] in note, key
    # Rule 7: each note runs to four short lines; no process or coined
    # tool words.
    assert drawing.NOTE_LINES_MAX == 4
    assert all(len(lines) <= 4 for lines in drawing.NOTE_LINES)
    assert "TOOL" not in drawing.NOTES and "FACED" not in drawing.NOTES
    # Round 3/6: the overall's one-line text stands 5 mm clear of the face
    # width's left witness line (the pinion's rear face, which drops with its
    # arrow to the text's height) and of the rear witness line.
    x, _y = drawing.SIDE_KEEP["OverallLength"]
    chars = len("(2.55)")
    assert drawing.OVERALL_TEXT_CHARS == chars
    half = chars * 0.00275 / 2
    assert x + half <= drawing.PINION_REAR_X - 0.005
    assert x - half >= drawing.REAR_X + 0.005
    # Left of it the GEAR DATA block ends before the rear witness line.
    assert drawing.GEAR_DATA_RIGHT < drawing.REAR_X


def test_rear_tap_takes_the_cup_screw_with_wall_and_lead_room() -> None:
    """#2425: the MHA-PD-VN-71 #2-56 on the axis, drilled #50 and bottom
    tapped (rule 12: full thread MIN, deeper drill); rule 17 at the journal's
    least g6 diameter over the thread's major."""
    from _hole_spec import TAP_DRILL_MM, THREAD_MAJOR_MM
    from _inch_wall_limits import WALL_TARGET_MM

    tap = spec.REAR_TAP_SPEC
    assert (tap.kind, tap.size, tap.end, tap.thread_class) == (
        "tapped_bottoming", "#2-56", "blind", "2B"
    )
    assert tap.depth_mm == spec.REAR_TAP_DRILL_DEPTH == pytest.approx(0.42 * spec.MM_PER_IN)
    assert tap.overrides_mm == {"ThreadDepth": spec.REAR_TAP_FULL_THREAD_MIN}
    assert spec.REAR_TAP_FULL_THREAD_MIN == pytest.approx(0.34 * spec.MM_PER_IN)
    assert spec.REAR_TAP_DRILL_DIA == TAP_DRILL_MM["#2-56"] == pytest.approx(0.070 * spec.MM_PER_IN)
    wall = (spec.JOURNAL_DIA_MIN - THREAD_MAJOR_MM["#2-56"]) / 2.0
    assert spec.REAR_TAP_WALL_WORST == pytest.approx(wall)
    assert wall >= WALL_TARGET_MM
    assert wall / spec.MM_PER_IN == pytest.approx(0.0813, abs=1e-4)
    lead = (
        spec.REAR_TAP_DRILL_DEPTH - printed_band_mm(2, unit=spec.UNIT)
        - spec.REAR_TAP_FULL_THREAD_MIN - 2.0 * spec.MM_PER_IN / 56.0
    )
    assert spec.REAR_TAP_LEAD_ROOM_MIN == pytest.approx(lead)
    assert lead / spec.MM_PER_IN == pytest.approx(0.0343, abs=1e-4)
    # The callout prints the drill at .XXX and both depths at .XX, and names
    # the screw it takes by number.
    assert drawing.REAR_TAP_CALLOUT_PRECISION == {
        "hw-tapdrldia": 3, "hw-threaddepth": 2, "hw-tapdrldepth": 2,
    }
    screw = _config.parts("pd-vn-transgear-knob-cup-screw")["number"]
    assert drawing.REAR_TAP_CALLOUT_BELOW == f"FOR {screw}" == "FOR MHA-PD-VN-71"
    # In the open field under the journal (r7: centred under the rear view,
    # the leader to the rows' lower corner struck the "#"; r6: up and left,
    # the rows ran past the border).  The rows' left end, and the 3 mm
    # shoulder before it, stand right of the rear witness line, so the hole
    # is left of the rows and the leader reaches their corner clear of them;
    # they stand under the journal's REF length and finish symbol, over the
    # overall's text and right of GEAR DATA.
    x, y = drawing.REAR_TAP_CALLOUT_XY
    half_w = drawing.REAR_TAP_CALLOUT_HALF_WIDTH
    half_h = drawing.REAR_TAP_CALLOUT_HALF_HEIGHT
    assert x - half_w - 0.003 > drawing.REAR_X + 0.002
    assert drawing.END_CENTER[0] < x - half_w
    assert x - half_w > drawing.GEAR_DATA_RIGHT + 0.010
    assert y + half_h < drawing.SIDE_KEEP["JournalLength"][1] - 0.008
    assert y + half_h < drawing.JOURNAL_FINISH_SYMBOL[1] - 0.010
    assert y - half_h > drawing.SIDE_KEEP["OverallLength"][1] + 0.012


def test_neck_is_the_knurl_wheels_run_out_at_the_title_block_row() -> None:
    # Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35): a .030
    # neck at F, Ø.20 at the .XX row; nothing fits on it, so its Ø carries
    # no limits, no link and no reason.
    assert spec.FRONT_RELIEF_DIA == 5.08 and spec.FRONT_RELIEF_DIA_PLACES == 2
    assert spec.FRONT_RELIEF_WIDTH == 0.762 and spec.FRONT_RELIEF_WIDTH_PLACES == 3
    assert spec.FRONT_CORNER_RADIUS == spec.FRONT_CORNER_RADIUS_MAX == 0.1016
    for retired in ("FRONT_RELIEF_DIA_TOL_TYPE", "FRONT_RELIEF_DIA_BAND"):
        assert not hasattr(spec, retired), retired
    assert "FrontReliefDia" not in drawing.DIMENSION_SUFFIXES
    assert "FrontReliefDia" not in drawing.DIMENSION_CALLOUTS_BELOW
    assert "FrontReliefDia" not in drawing.DIMENSION_CALLOUTS_ABOVE
    # The wheel runs out in it (its largest Ø under the knurl blank) and the
    # cutter clears its corners.
    assert spec.FRONT_RELIEF_DIA_MAX < spec.KNURL_BLANK_DIA
    assert spec.FRONT_NECK_AIR_MIN > 0.0
    # Its width keeps .XXX and links note 2: at its widest the knurl keeps
    # its least engaged length in the collar; the .XX row's widest would
    # not.  A length carries its value alone.
    xx = printed_band_mm(2, unit=spec.UNIT)
    assert spec.KNURL_LENGTH_MIN == pytest.approx(
        spec.KNURL_FRONT_FROM_F - xx - spec.FRONT_RELIEF_WIDTH_MAX
    )
    assert spec.KNURL_LENGTH_MIN == pytest.approx(0.045 * spec.MM_PER_IN)
    assert spec.KNURL_FRONT_FROM_F - xx - (spec.FRONT_RELIEF_WIDTH + xx) < spec.KNURL_LENGTH_MIN
    assert drawing.DIMENSION_SUFFIXES["FrontReliefWidth"] == f" {drawing.KNURL_LENGTH_LINK}"
    for name in ("FrontReliefWidth", "JournalLength"):
        assert name not in drawing.DIMENSION_CALLOUTS_BELOW, name


def test_neck_corner_radius_prints_a_maximum_from_sharp() -> None:
    # R.004 MAX: the modelled corner is the largest acceptable.  The limit
    # word is the drawing's uppercase suffix (swTolMAX prints "max.").
    assert spec.FRONT_CORNER_RADIUS_TOL_TYPE == 0
    assert drawing.DIMENSION_SUFFIXES["FrontCornerRadius"] == " MAX"
    assert spec.FRONT_CORNER_RADIUS_PLACES == 3
    assert spec.FRONT_CORNER_RADIUS == spec.FRONT_CORNER_RADIUS_MAX
    # The narrowest neck keeps a straight floor between two maximum corners.
    assert spec.FRONT_RELIEF_WIDTH_MIN > 2.0 * spec.FRONT_CORNER_RADIUS_MAX


def test_journal_root_prints_a_maximum_the_ring_mouths_clear() -> None:
    # Owner audit 2026-11-29 (inside-corner seats): the MHA-PD-15 ring seats
    # on the pinion's rear face over the journal's root, so the root prints
    # R.004 MAX (the sharp-nose tool) and both ring mouths' least chamfer
    # covers it (c >= r with the ring pushed onto the journal).
    assert spec.JOURNAL_CORNER_RADIUS_MAX == pytest.approx(0.004 * 25.4)
    assert spec.JOURNAL_CORNER_RADIUS_TOL_TYPE == 0
    assert spec.JOURNAL_CORNER_RADIUS_PLACES == 3
    assert drawing.DIMENSION_SUFFIXES["JournalCornerRadius"] == " MAX"
    assert "JournalCornerRadius" in drawing.SIDE_KEEP
    assert min(spec.RING_MOUTH_CHAMFER_LIMITS) >= spec.JOURNAL_CORNER_RADIUS_MAX


def test_complete_nominal_native_volume_uses_full_face_gaps_and_the_knurl_envelope() -> None:
    lower, upper = spec.expected_volume_bounds_mm3()
    from _holes import blind_hole_volume_mm3

    rear_tap = blind_hole_volume_mm3(spec.REAR_TAP_DRILL_DIA, spec.REAR_TAP_DRILL_DEPTH)
    assert spec.REAR_TAP_VOLUME == pytest.approx(rear_tap)
    c, r_journal = spec.REAR_CHAMFER, spec.JOURNAL_DIA / 2.0
    rear_chamfer = math.pi * c * c * (r_journal - c / 3.0)
    assert spec.REAR_CHAMFER_VOLUME == pytest.approx(rear_chamfer)
    # The chamfer is sketched in the journal profile, so V_JOURNAL carries
    # it, and the root's quarter-torus at the pinion's rear face.
    corner = spec.JOURNAL_CORNER_RADIUS_MAX
    root = 2.0 * math.pi * (
        (1.0 - math.pi / 4.0) * r_journal * corner**2
        + (5.0 / 6.0 - math.pi / 4.0) * corner**3
    )
    assert part.V_JOURNAL == pytest.approx(
        math.pi * r_journal**2 * spec.JOURNAL_LENGTH - rear_chamfer + root
    )
    # The knurl is its crest envelope, line to line with the collar's ream,
    # in the build's V_STUD; the cosmetic thread cuts nothing.
    turned = (
        math.pi * spec.STOCK_PROFILE.blank_radius_mm**2 * spec.FACE_WIDTH
        + part.V_STUD + part.V_JOURNAL - rear_tap
    )
    straight = spec.TEETH * spec.STOCK_PROFILE.gap_area_mm2 * spec.FACE_WIDTH
    assert lower <= turned - straight <= upper
    assert upper - lower <= 1e-6
    # Negative control: the retired straight pass to 4.65, its endcut
    # omitted, cannot meet the oracle.
    partial = spec.TEETH * spec.STOCK_PROFILE.gap_area_mm2 * 4.65
    assert turned - partial > upper


def test_every_native_dimension_is_placed_once_with_model_places() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    keeps = (drawing.SIDE_KEEP, drawing.DETAIL_KEEP, drawing.ENLARGED_KEEP)
    assert sum(len(keep) for keep in keeps) == len(marked)
    assert set().union(*keeps) == marked
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked
    # The front end view carries no dimension.
    assert not hasattr(drawing, "END_KEEP")
    # The gear's acceptance prints as native dimensions in the 4:1 view from
    # the tip (codjiflo P2 on cb74f3d8d): the span over two teeth from its
    # driven carrier, the root envelope's MIN from its hidden circle.  The
    # gear data block carries neither, as MHA-PD-06's.
    assert spec.DRAWING_DIMENSIONS["SpanProfile"] == {"ToothSpan"}
    assert spec.DRAWING_DIMENSIONS["RootProfile"] == {"RootDia"}
    assert spec.DRAWING_PRECISION["SpanProfile"] == {"ToothSpan": spec.SPAN_PLACES}
    assert spec.DRAWING_PRECISION["RootProfile"] == {"RootDia": spec.ROOT_DIA_PLACES}
    assert set(drawing.ENLARGED_KEEP) == {"ToothSpan", "RootDia"}
    # The span prints in VIEW C with its limits, not again in the block.
    assert "SPAN OVER" not in drawing.GEAR_DATA_NOTE
    assert "ROOT" not in drawing.GEAR_DATA_NOTE
    assert "RootInspectionProfile" not in spec.DRAWING_DIMENSIONS
    assert "TipChamfer" not in marked  # "CHAMFER 45 DEG TO MINOR" sizes it
    assert not {"FullDepth", "CutterRunout"} & marked
    assert not {"FullDepth", "CutterRunout"} & set(drawing.SIDE_KEEP)
    assert {"OverallLength", "KnurlDia", "KnurlFromTip"} <= set(drawing.SIDE_KEEP)
    assert set(drawing.DETAIL_KEEP) == {"FrontReliefDia", "FrontReliefWidth", "FrontCornerRadius"}
    assert spec.DRAWING_PRECISION["StudProfile"]["ThreadBlankDia"] == 3
    assert spec.DRAWING_PRECISION["StudProfile"]["KnurlDia"] == spec.KNURL_DIA_PLACES == 4
    # The journal's length controls; the overall prints as a reference.  The
    # journal's Ø is made to fit the bush's reamed bore (rule 4): REF.
    assert spec.DRAWING_PRECISION["JournalProfile"]["JournalLength"] == 2
    references = {
        "OverallLength": False,
        "JournalDia": True,
        "ThreadBlankDia": True,
    }
    assert drawing.REFERENCE_DIMENSIONS == references


def test_journal_rear_chamfer_seats_the_end_flat_on_the_cup_web() -> None:
    """#2425: an explicit .015 X 45° whose least leg clears the MHA-PD-16
    pilot's R.005 MAX floor corner, inside the tap mouth's discounted thread,
    leaving the rear face a flat land; sketched in the journal profile and
    printed by its own sketch dimension under the rear end."""
    import pd_transgear_knob_cup_spec as cup
    from _hole_spec import THREAD_MAJOR_MM

    inch = spec.MM_PER_IN
    assert spec.REAR_CHAMFER == pytest.approx(0.015 * inch)
    assert spec.REAR_CHAMFER_PLACES == 3
    assert spec.REAR_CHAMFER_MIN == pytest.approx(0.010 * inch)
    assert spec.REAR_CHAMFER_MIN >= cup.PILOT_FLOOR_R_MAX
    assert spec.REAR_CHAMFER_MAX <= spec.REAR_TAP_PITCH + spec.EDGE_BREAK_MAX + 1e-9
    land = (
        spec.JOURNAL_DIA_MIN / 2.0 - spec.REAR_CHAMFER_MAX
        - (THREAD_MAJOR_MM[spec.REAR_TAP_THREAD] / 2.0 + spec.EDGE_BREAK_MAX)
    )
    assert spec.REAR_FACE_LAND_MIN == pytest.approx(land)
    assert land > 0.0
    # Sketched in the journal profile (a chamfer feature's dimension did not
    # import, farm r3) and marked: its axial leg prints as a native
    # dimension.  Over the rear corner it struck detail B's ".016 SEE NOTE 4"
    # and ".007" (farm r6); as a "REAR END" row of the journal Ø's callout
    # nothing tied it to the chamfer and its third place stated no function
    # (machinist review r10).  It stands under the rear end, " X 45°" its
    # suffix and the function on the row under it; no note carries it.
    assert "RearChamferSize" in spec.DRAWING_DIMENSIONS["JournalProfile"]
    assert spec.DRAWING_PRECISION_BY_NAME["RearChamferSize"] == 3
    assert "JournalDia" not in drawing.DIMENSION_CALLOUTS_BELOW
    for name in ("REAR_CHAMFER_NOTE", "JOURNAL_DIA_BELOW"):
        assert not hasattr(drawing, name)
    assert not hasattr(spec, "REAR_CHAMFER_CALLOUT")
    assert drawing.DIMENSION_SUFFIXES["RearChamferSize"] == " X 45\u00b0"
    cup_number = _config.parts("pd-transgear-knob-cup")["number"]
    function = drawing.DIMENSION_CALLOUTS_BELOW["RearChamferSize"]
    assert function == drawing.REAR_CHAMFER_FUNCTION == f"CLEARS {cup_number}"
    assert "\n" not in function
    # The two rows centre under the journal's left half: right of the rear
    # witness line, left of the journal Ø's lower arrow, under the outline
    # and over the journal length's "(1.55)" row.
    x, y = drawing.SIDE_KEEP["RearChamferSize"]
    half = drawing.REAR_CHAMFER_BLOCK_HALF_WIDTH
    outline = drawing._sheet_y(-spec.JOURNAL_DIA / 2.0)
    assert x - half > drawing.REAR_X + 0.005
    assert x + half < drawing.SIDE_KEEP["JournalDia"][0] - 0.003
    assert y + 0.002 < outline - 0.002
    assert y - 0.002 - 0.0055 > drawing.SIDE_KEEP["JournalLength"][1] + 0.003 + 0.001
    # The journal's finish moved right of the block and the "(1.55)".
    assert drawing.JOURNAL_FINISH_SYMBOL[0] - 0.0064 > x + half + 0.010


def test_knurl_prints_reference_crests_with_its_press_fit_callout() -> None:
    # Rule 4 form 2 (owner ruling 2026-11-29 (#3902, operation video
    # 2:07/3:35)): the crests are turned last to the MHA-PD-22 collar's
    # reamed bore as measured plus the interference, so the Ø prints REF and
    # the callout names the knurl, its mate and the fit.  The part authors
    # both (fleet issue #1942); the sheet only reads them back.
    rows = spec.KNURL_CALLOUT.splitlines()
    assert rows == [
        "STRAIGHT KNURL 40 TPI",
        f"PRESS FIT IN {spec.DRIVE_COLLAR_NUMBER} BORE",
        "CRESTS TO MEASURED BORE +.0010/+.0020",
    ]
    assert drawing.PART_DIMENSION_CALLOUTS == {"KnurlDia": spec.KNURL_CALLOUT}
    for lane in (
        drawing.DIMENSION_CALLOUTS_ABOVE, drawing.DIMENSION_CALLOUTS_BELOW,
        drawing.DIMENSION_SUFFIXES, drawing.REFERENCE_DIMENSIONS,
    ):
        assert "KnurlDia" not in lane
    assert (spec.KNURL_DIA_TEXT_PREFIX, spec.KNURL_DIA_TEXT_SUFFIX) == ("(<MOD-DIAM>", ")")
    assert spec.inch_text(spec.KNURL_DIA, 4) == ".2510"
    assert "_knurl_dia_reference(adapter)" in Path(part.__file__).read_text(encoding="utf-8")
    # The analysis crest band: the bore's H7 and the interference.
    assert spec.KNURL_DIA_MIN == pytest.approx(spec.KNURL_DIA + min(spec.KNURL_INTERFERENCE))
    assert spec.KNURL_DIA_MAX == pytest.approx(
        spec.KNURL_DIA + max(spec.REAM_H7) + max(spec.KNURL_INTERFERENCE)
    )
    # The edge-break note is one short line leadered to a tooth; the collar's
    # bearing on F is the paper-drive assembly step's, not this sheet's.
    assert "\n" not in drawing.TOOTH_EDGE_NOTE
    assert not hasattr(drawing, "BEARING_LEADER_NOTE")
    assert not hasattr(spec, "DRAWING_NOTES")


def test_model_bands_and_source_linked_properties() -> None:
    bands = model_toleranced_dimensions(part)
    # Made to fit, printed REF, or a title-block size: none carries a native
    # tolerance.
    for name in (
        ("StudProfile", "KnurlDia"), ("JournalProfile", "JournalDia"),
        ("StudProfile", "FrontReliefDia"),
    ):
        assert name not in bands, name
    assert bands[("StudProfile", "OutsideDia")] == "*deviations(OUTSIDE_DIA_BAND)"
    assert bands[("GearBlank", "FaceWidth")] == "FACE_WIDTH_BAND"
    assert spec.FACE_WIDTH_BAND == FIT_LENGTH_BAND_IN
    assert spec.FACE_WIDTH_BAND < printed_band_mm(spec.FACE_WIDTH_PLACES, unit=spec.UNIT)
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS
    controls = {control.key: control for control in spec.GEOMETRIC_CONTROLS}
    assert set(drawing.CONTROL_ATTACHMENTS) == set(controls) == {"knurl_total_runout"}
    assert drawing.CONTROL_VIEWS == {"knurl_total_runout": "detail"}
    control = controls["knurl_total_runout"]
    assert control.datums == ("A",)
    assert float(control.tolerance) * 25.4 == pytest.approx(spec.KNURL_TOTAL_RUNOUT)
    assert control.face.diameter_mm == spec.KNURL_DIA
    assert spec.KNURL_FRONT_Z < control.face.contains_z_mm < spec.KNURL_REAR_Z
    assert not hasattr(spec, "ROOT_ACCEPTANCE")
    # The model value prints with the limit word after it: the circle is
    # the printed limit, floored from every accepted corner's root.  The
    # limit word is the drawing's uppercase suffix (swTolMIN prints "min.").
    assert spec.ROOT_DIA_TOL_TYPE == 0
    assert drawing.DIMENSION_SUFFIXES["RootDia"] == " MIN"
    assert spec.ROOT_DIA_MIN <= spec.ROOT_DIA_EXACT_MIN < spec.ROOT_DIA_MIN + 0.0254
    assert spec.ROOT_PREFIX == "ROOT ENVELOPE <MOD-DIAM>"


def test_supported_certified_pin_inspects_all_actual_finite_corners() -> None:
    pin_diameter = spec.TOOTH_SPACE_GAUGE_PIN_DIA_MM
    assert pin_diameter == 1.016  # .040
    contacts = spec.tooth_space_gauge_contacts(pin_diameter)
    profiles = spec.manufactured_profiles()
    assert len(contacts) == len(profiles) == 4
    for profile, contact in zip(profiles, contacts, strict=True):
        assert profile.flank_parameter_min < contact.parameter < profile.flank_parameter_max
        assert contact.root_air_mm > 0.0 and contact.tip_air_mm > 0.0
        assert contact.center_radius_error_bound_mm > 0.0
        assert math.dist(contact.flank_point_mm, (contact.center_radius_mm, 0.0)) == pytest.approx(pin_diameter / 2)
    assert min(c.root_air_mm for c in contacts) == spec.TOOTH_SPACE_GAUGE_ROOT_AIR_MIN_MM
    assert min(c.tip_air_mm for c in contacts) == spec.TOOTH_SPACE_GAUGE_TIP_AIR_MIN_MM


def test_indicator_grade_has_one_live_source_and_span_does_not_certify_eccentricity() -> None:
    from _gear_quality import toothspace_runout_tir_mm

    assert spec.TOOTH_SPACE_RUNOUT_TIR_MM == toothspace_runout_tir_mm() == 0.0508
    assert spec.TOOTH_SPACE_CALLOUT.splitlines()[0].startswith("TOOTH SPACE RUNOUT ")
    # A plain .001 inch step that never exceeds the booked grade (F3).
    printed = spec.TOOTH_SPACE_RUNOUT_TIR_TEXT
    assert printed.startswith(".") and len(printed) == 4
    assert float(printed) * spec.MM_PER_IN <= spec.TOOTH_SPACE_RUNOUT_TIR_MM + 1e-12
    assert spec.TOOTH_SPACE_CALLOUT_PROPERTY == "Tooth Space Inspection"
    assert all(word not in spec.TOOTH_SPACE_CALLOUT for word in ("CANDIDATE", "TODO", "GATE"))
    contact = toothspace_gauge_contact_mm(spec.STOCK_PROFILE, spec.TOOTH_SPACE_GAUGE_PIN_DIA_MM)
    eccentricity = 0.04
    a, b = span_contact_points_mm(spec.STOCK_PROFILE, spec.SPAN_TEETH)
    assert spec.TOOTH_SPACE_RUNOUT_TIR_MM > 0.0
    moved = tuple((x + eccentricity, y) for x, y in (a, b))
    assert math.dist(*moved) == pytest.approx(math.dist(a, b))
    indication = (contact.center_radius_mm + eccentricity) - (contact.center_radius_mm - eccentricity)
    assert indication == pytest.approx(2 * eccentricity)
    assert indication > spec.TOOTH_SPACE_RUNOUT_TIR_MM


@pytest.mark.parametrize("pin_diameter", [0.001, 10.0, 0.0, math.nan])
def test_wrong_inspection_pin_cannot_certify_an_unsupported_contact(pin_diameter: float) -> None:
    with pytest.raises(ValueError):
        toothspace_gauge_contact_mm(spec.STOCK_PROFILE, pin_diameter)


def test_shared_callout_takes_the_one_formed_edge_through_the_contact() -> None:
    import paper_drive_stock_drawing as ink

    contact = (2.5, 1.5, 0.0)
    flank = ink.EdgeReading("flank", (2.5, 1.505, 0.0), False)
    neighbour = ink.EdgeReading("next flank", (2.5, 1.52, 0.0), False)
    root_line = ink.EdgeReading("root line", contact, True)
    far_face = ink.EdgeReading("far face flank", (2.5, 1.5, 5.9), False)
    assert ink.flank_at_contact([neighbour, root_line, flank, far_face], contact) is flank
    # Run 11: the knob's hit test took a line or circle; the feed's took the
    # far face's partial-depth flank 0.23 mm off; the rack's a neighbour.
    with pytest.raises(RuntimeError, match=r"matched 0 of 3 drawn edges; nearest: line/circle 0\.0000"):
        ink.flank_at_contact([root_line, neighbour, far_face], contact)
    twin = ink.EdgeReading("twin", (2.5, 1.495, 0.0), False)
    with pytest.raises(RuntimeError, match="matched 2 of 2"):
        ink.flank_at_contact([flank, twin], contact)
    with pytest.raises(RuntimeError, match="matched 0 of 0 drawn edges; nearest: none"):
        ink.flank_at_contact([], contact)


class _DrawnEdge:
    """A view edge as COM answers it: closest point (m) and curve kind."""

    def __init__(self, closest_mm, *, straight: bool = False) -> None:
        self.closest_m = tuple(value / 1000.0 for value in closest_mm)
        self.curve = SimpleNamespace(IsLine=lambda: straight, IsCircle=lambda: False)

    def GetClosestPointOn(self, *_point):
        return self.closest_m

    def GetCurve(self):
        return self.curve


_LANDING = (0.120, 0.080)


def _callout_seat(monkeypatch: pytest.MonkeyPatch, *, landed=_LANDING, attached=(1,)):
    """Run the shared callout on a recording sheet; return its parts and the contact (mm)."""
    import paper_drive_stock_drawing as ink

    kwargs = dict(
        profile=spec.STOCK_PROFILE,
        actual_pin_diameter_mm=spec.TOOTH_SPACE_GAUGE_PIN_DIA_MM,
        rotate_rad=0.3,
        axial_station_mm=spec.FACE_WIDTH,
        property_name=spec.TOOTH_SPACE_CALLOUT_PROPERTY,
        note_xy=(0.150, 0.100),
    )
    contact = toothspace_gauge_contact_mm(spec.STOCK_PROFILE, kwargs["actual_pin_diameter_mm"])
    x, y = ink._rotate(contact.flank_point_mm, kwargs["rotate_rad"])
    edges = {
        "neighbour": _DrawnEdge((x + 0.2, y, spec.FACE_WIDTH)),
        "root line": _DrawnEdge((x, y, spec.FACE_WIDTH), straight=True),
        "flank": _DrawnEdge((x, y + 0.004, spec.FACE_WIDTH)),
        "far face": _DrawnEdge((x, y, 0.0)),
    }
    seat = MagicMock()
    draw = seat.adapter.currentModel
    draw.SelectionManager.SetSelectionPoint2.return_value = True
    annotation = draw.InsertNote.return_value.GetAnnotation.return_value
    annotation.SetLeader3.return_value = 0
    annotation.SetPosition2.return_value = True
    annotation.GetAttachedEntityCount3.return_value = len(attached)
    annotation.GetAttachedEntityTypes.return_value = attached
    annotation.GetLeaderCount.return_value = 1
    annotation.IsDangling.return_value = False
    annotation.GetLeaderPointsAtIndex.return_value = (0.15, 0.10, 0.0, *landed, 0.0)
    monkeypatch.setattr(ink, "visible_view_entities", lambda _view, _kind, label: list(edges.values()))
    monkeypatch.setattr(
        ink, "_com_invoke", lambda obj, _interface, method, *args: getattr(obj, method)(*args)
    )
    monkeypatch.setattr(ink, "_early_bound", lambda obj, _interface: obj)
    monkeypatch.setattr(ink, "model_point_in_view", seat.model_point_in_view)
    seat.model_point_in_view.return_value = _LANDING
    monkeypatch.setattr(ink, "_select_view_entity", seat._select_view_entity)
    monkeypatch.setattr(ink, "rebuild_drawing", seat.rebuild_drawing)
    return ink, seat, edges, kwargs, (x, y)


def test_shared_callout_attaches_one_leader_to_the_flank_at_the_gauge_contact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ink, seat, edges, kwargs, (x, y) = _callout_seat(monkeypatch)
    view = object()
    note = ink.add_toothspace_callout(seat.adapter, view, **kwargs)

    draw = seat.adapter.currentModel
    assert note is draw.InsertNote.return_value
    # The contact is projected at the inspected end face, in metres.
    projected = seat.model_point_in_view.call_args
    assert projected.args[1] is view
    assert projected.args[2] == pytest.approx((x / 1e3, y / 1e3, spec.FACE_WIDTH / 1e3))
    # The formed flank through it is selected by entity, the landing is that
    # selection's point, and the note linked to the part's control rides it.
    selected = seat._select_view_entity.call_args
    assert selected.args[1:3] == (view, "EDGE") and selected.kwargs["entity"] is edges["flank"]
    names = [name for name, _args, _kwargs in seat.mock_calls]
    order = [
        names.index("_select_view_entity"),
        names.index("adapter.currentModel.SelectionManager.SetSelectionPoint2"),
        names.index("adapter.currentModel.InsertNote"),
        names.index("rebuild_drawing"),
        names.index("adapter.currentModel.ClearSelection2"),
    ]
    assert order == sorted(order)
    draw.SelectionManager.SetSelectionPoint2.assert_called_once_with(1, -1, *_LANDING, 0.0)
    draw.InsertNote.assert_called_once_with(property_link(spec.TOOTH_SPACE_CALLOUT_PROPERTY))
    annotation = note.GetAnnotation.return_value
    annotation.SetPosition2.assert_called_once_with(*kwargs["note_xy"], 0.0)


@pytest.mark.parametrize(
    ("readback", "message"),
    [
        ({"landed": (_LANDING[0] + 0.002, _LANDING[1])}, "leader attachment moved"),
        ({"attached": (1, 1)}, "exactly one EDGE attachment"),
        ({"attached": (2,)}, "exactly one EDGE attachment"),
    ],
)
def test_shared_callout_fails_on_a_wrong_attachment_or_a_moved_landing(
    monkeypatch: pytest.MonkeyPatch, readback: dict, message: str
) -> None:
    ink, seat, _edges, kwargs, _contact = _callout_seat(monkeypatch, **readback)
    with pytest.raises(RuntimeError, match=message):
        ink.add_toothspace_callout(seat.adapter, object(), **kwargs)


def test_shared_callout_refuses_a_landing_the_sheet_did_not_take(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ink, seat, _edges, kwargs, _contact = _callout_seat(monkeypatch)
    seat.adapter.currentModel.SelectionManager.SetSelectionPoint2.return_value = False
    with pytest.raises(RuntimeError, match="failed to set the flank landing"):
        ink.add_toothspace_callout(seat.adapter, object(), **kwargs)
    seat.adapter.currentModel.InsertNote.assert_not_called()


@pytest.mark.parametrize(
    ("spec_module", "pin_name"),
    [
        ("pd_rack_pinion_spec", "TOOTH_SPACE_GAUGE_PIN_DIA_MM"),
        ("pd_transgear_feed_pinion_spec", "TOOTHSPACE_GAUGE_DIA_MM"),
        ("pd_transgear_knob_shaft_spec", "TOOTH_SPACE_GAUGE_PIN_DIA_MM"),
    ],
)
def test_flank_ends_lie_far_outside_the_contact_tolerance(spec_module: str, pin_name: str) -> None:
    """Root-fillet and tip edges meet the flank only at its ends; each end
    must sit over 20x the contact tolerance from the gauge contact."""
    import importlib

    import paper_drive_stock_drawing as ink

    owner = importlib.import_module(spec_module)
    profile = owner.STOCK_PROFILE
    contact = toothspace_gauge_contact_mm(profile, getattr(owner, pin_name))
    for parameter in (profile.flank_parameter_min, profile.flank_parameter_max):
        end = profile.flank_point(parameter)
        assert math.dist(contact.flank_point_mm, end) > 20.0 * ink.CONTACT_TOLERANCE_MM


def test_single_native_solid_volume_has_no_adapter_fallback(monkeypatch) -> None:
    import paper_drive_stock_native as native

    class Body:
        def GetType(self):
            return 0

        def GetMassProperties(self, density):
            assert density == 1.0
            return (0.0, 0.0, 0.0, 1.25e-9, 0.0, 1.25e-9, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    class NativePart:
        def __init__(self, bodies):
            self.bodies = bodies

        def GetBodies2(self, kind, visible_only):
            assert kind == 0 and visible_only is False
            return self.bodies

    monkeypatch.setattr(native, "_early_bound", lambda value, interface: value)
    model = NativePart((Body(),))
    adapter = SimpleNamespace(currentModel=model)
    assert native.measure_one_solid_body_volume(adapter) == pytest.approx(1.25)
    for bodies in (None, (), (None,), (Body(), Body())):
        model.bodies = bodies
        with pytest.raises(RuntimeError, match="one native solid"):
            native.measure_one_solid_body_volume(adapter)


def test_part_record_and_running_finishes() -> None:
    config = _config.parts("pd-transgear-knob-shaft")
    assert config["number"] == "MHA-PD-08"
    # Owner material ruling: the generic grade, not a bar standard.
    assert config["material"] == "LOW-CARBON STEEL, E.G. 1018 CF"
    assert config["material_specification"] == "LOW-CARBON STEEL, E.G. 1018 CF"
    assert int(config["quantity"]) == 1
    # One running surface; the knurl is a press seat with no finish mark.
    faces = {control.key: control.face for control in spec.SURFACE_FINISHES}
    assert set(faces) == {"journal"}
    assert faces["journal"].diameter_mm == spec.JOURNAL_DIA
    # The face width's band names its stack and the parts it stacks with to
    # place F, by drawing number (round 2 blocker), in two lines.
    face = drawing.DIMENSION_CALLOUTS_BELOW["FaceWidth"]
    assert face == spec.FACE_WIDTH_CALLOUT
    assert face.splitlines() == [
        f"{STACK_NAME} WITH",
        f"{_config.parts('pd-transgear-knob-thrust-ring')['number']}, "
        f"{_config.parts('pd-transgear-knob-bush')['number']}",
    ]
    import transgear_cluster_fit as cluster

    # #2425: the bush's hub face, not the plate's, places F.
    members = {term[0].split()[0] for term, _sign in cluster.F_CHAIN}
    assert members == {"MHA-PD-08", "MHA-PD-15", "MHA-PD-28"}
    assert all(number in face for number in members - {"MHA-PD-08"})
    assert "TipChamfer" not in drawing.DIMENSION_CALLOUTS_BELOW


def test_tight_bands_name_their_mates_once_by_name_and_number() -> None:
    above, below = drawing.DIMENSION_CALLOUTS_ABOVE, drawing.DIMENSION_CALLOUTS_BELOW
    # The journal Ø's mate link is its above-callout (its below row carries
    # the rear chamfer), so the above lane wins the merge.
    callouts = {**below, **above}
    # The journal's running fit is one numbered note its Ø links (rule 4:
    # one feature names its mate once), the mate by its config title and
    # number.
    links = {
        "JournalDia": (drawing.JOURNAL_FIT_NOTE, "pd-transgear-knob-bush", "RUNNING FIT IN"),
    }
    notes = dict(drawing.NOTE_TEXTS)
    printed = " ".join(drawing.NOTES.split())
    for name, (number, key, fit) in links.items():
        assert callouts[name] == f"SEE NOTE {number}", name
        part_ = _config.parts(key)
        mate = f"{fit} {part_['title'].upper().removeprefix('TRANSGEAR ')} {part_['number']}"
        assert notes[number].startswith(mate), name
        assert f"{number}. {notes[number]}" in printed, name
    # The fit mates are the notes'; only the face width's stack callout names
    # MHA-PD-28, as a stack member.
    for name, text in callouts.items():
        assert "MHA-PD-22" not in text, name
        assert name == "FaceWidth" or "MHA-PD-28" not in text, name
    # The collar is named once on the sheet's notes, by note 2 (the knurl's
    # engaged length); the knurl's press fit names it on its own callout,
    # authored on the part.
    assert sum("MHA-PD-22" in text for _number, text in drawing.NOTE_TEXTS) == 1
    knurl = drawing.PART_DIMENSION_CALLOUTS["KnurlDia"]
    assert f"PRESS FIT IN {spec.DRIVE_COLLAR_NUMBER} BORE" in knurl.splitlines()
    assert all(len(line) <= drawing.NOTES_LINE_CHARS_MAX for line in drawing.NOTES.splitlines())
    # The journal is made to fit: its note says how it is accepted (by feel
    # in the bush's reamed bore), with no number and no reason;
    # the clearance the analysis bands give is consumed by the stacks only.
    low, high = drawing.JOURNAL_CLEARANCE_MM
    assert low == pytest.approx(
        bush.BORE_DIA + min(bush.BORE_DIA_LIMITS) - spec.JOURNAL_DIA - max(spec.JOURNAL_DIA_BAND)
    )
    assert 0.0 < low < high
    journal_note = notes[drawing.JOURNAL_FIT_NOTE]
    assert journal_note.endswith(": TURN TO ITS REAMED BORE, TURNS FREE WITH NO SHAKE.")
    assert not any(ch.isdigit() for ch in journal_note.split(":", 1)[1])
    assert "CLEARANCE" not in printed.split("2. ")[0]
    # The relief's plain clearance names its mate by number.
    assert _config.parts("pd-transgear-thumbnut")["number"] in above["ReliefDia"]
    # The mesh mate is the gear data block's alone; the tooth tips and the
    # span link it as their route (F5), naming no mate themselves; the span's
    # controlling limits name their matched fit, worded as MHA-PD-06's.
    assert callouts["OutsideDia"] == drawing.GEAR_DATA_LINK
    assert callouts["ToothSpan"] == "MATCHED FIT,\nSEE GEAR DATA"
    disc_part = _config.parts("pd-rack-pinion")
    # The mate's number wraps onto its own continuation line (#2019).
    assert (
        f"MATES WITH:  {disc_part['title'].upper()}\n   {disc_part['number']}"
        in drawing.GEAR_DATA_NOTE
    )
    # Vertical Ø callouts go above their text (a below one would sit on the
    # Ø's own line).
    assert not set(above) & set(below)
    assert set(below) & set(drawing.DIMENSION_SUFFIXES) == {"RearChamferSize"}


def test_gear_data_span_fit_is_accepted_by_the_trial_with_the_mate() -> None:
    # The block's last row, worded as MHA-PD-06's: the span's matched fit
    # accepted by running on the mate; no feeler backlash row (owner ruling
    # 2026-11-24, audit part 2 question C2).
    rows = " ".join(" ".join(drawing.GEAR_DATA_NOTE.splitlines()[-2:]).split())
    assert rows == "SPAN MATCHED FIT: RUNS ON MATE WITH NO TIGHT SPOT"
    # Fit audit part 2, B7: the row above it names the cutting aim and the
    # trial that accepts the pair, MHA-PD-00's located step.
    span = " ".join(" ".join(drawing.GEAR_DATA_NOTE.splitlines()[-5:-2]).split())
    assert span == (
        "SPAN: CUT TO THE LIMITS SHOWN; PROVED AT MHA-PD-00 STEP 12 BY THE TRIAL MESH"
    )
    assert drawing.TRIAL_MESH_STEP == steps.step_ref("arm-plate-located")
    assert "FEELER" not in drawing.GEAR_DATA_NOTE
    assert "BACKLASH" not in drawing.GEAR_DATA_NOTE


def test_gear_data_block_ends_left_of_the_rear_witness_line() -> None:
    # Round 1: the backlash row ran under the overall's and the journal's
    # rear witness line (REAR_X), which drops past the block to the last row.
    widest = max(map(len, drawing.GEAR_DATA_NOTE.splitlines()))
    right = drawing.GEAR_DATA_XY[0] + (
        widest * drawing.NOTE_CHAR_WIDTH_PER_HEIGHT * drawing.GEAR_DATA_CHAR_HEIGHT
    )
    assert right == pytest.approx(drawing.GEAR_DATA_RIGHT)
    assert right < drawing.REAR_X - 0.003
    # The round-1 render's measure: 39 characters at 2.5 mm ran 66 mm.
    assert 39 * drawing.NOTE_CHAR_WIDTH_PER_HEIGHT * 0.0025 >= 0.066


def _inside(point_mm, focus_mm, radius_mm) -> bool:
    return math.dist(point_mm, focus_mm) < radius_mm


def test_neck_detail_fence_holds_every_detail_reference() -> None:
    # A crop drops a dimension whose reference it cuts away: FrontReliefDia
    # measures from the axis to the floor, FrontReliefWidth from F's origin
    # to the step, the corner R is its arc; both floors carry the Ø's arrows,
    # and the knurl's runout frame lands on the knurl's top.
    focus, radius = drawing.DETAIL_FOCUS_MM, drawing.DETAIL_RADIUS_MM
    floor = spec.FRONT_RELIEF_DIA / 2.0
    width = spec.FRONT_RELIEF_WIDTH
    corner = spec.FRONT_CORNER_RADIUS
    knurl = spec.KNURL_DIA / 2.0
    references = [
        (0.0, 0.0),
        (-width, 0.0),
        (-corner, floor + corner),
        (-width, knurl),
        *((-z, sign * floor) for z in (corner, width - corner) for sign in (1, -1)),
        (-0.20, -floor),  # the Ø's lower arrow
        (drawing.KNURL_LANDING_Z_MM, knurl),
    ]
    for point in references:
        assert _inside(point, focus, radius), point
    # Sheet: the crop is inside the sheet border, the frame over its upper
    # right.
    center, crop = drawing.DETAIL_CENTER, drawing.DETAIL_CROP_RADIUS
    assert crop == pytest.approx(radius * drawing.DETAIL_SCALE[0] / 1000.0)
    assert center[0] - crop > 0.0254 / 2 and center[1] + crop < 0.2667
    frame_x, frame_top = drawing.KNURL_RUNOUT_FRAME
    # The frame's box corner nearest the crop stands clear of the circle.
    corner_xy = (frame_x, frame_top - drawing._FRAME_HEIGHT)
    assert corner_xy[0] > center[0]
    assert math.dist(corner_xy, center) - crop >= 0.002
    assert frame_top <= 0.2667 - 0.004
    # The landing is on the knurl's top behind the neck step, inside the
    # crop; the leader descends from the shoulder on the box's left.
    landing = drawing.KNURL_RUNOUT_LANDING
    assert -spec.KNURL_FRONT_FROM_F < drawing.KNURL_LANDING_Z_MM < -width
    assert landing[1] == pytest.approx(drawing._detail_xy(0.0, knurl)[1])
    assert math.dist(landing, center) < crop - 0.0005
    shoulder_x = frame_x - drawing._FRAME_SHOULDER
    assert shoulder_x > landing[0]
    assert frame_top - drawing._FRAME_HEIGHT / 2.0 > landing[1]
    # The box stands over the knurl Ø's block and left of the relief's.
    assert frame_top - drawing._FRAME_HEIGHT > drawing.KNURL_BLOCK.ymax + 0.010
    assert frame_x + drawing._FRAME_WIDTH < _dia_block("ReliefDia")[1] - 0.002
    # The Ø's line rises over the straight floor, left of the leader.
    dia_x = drawing.DETAIL_KEEP["FrontReliefDia"][0]
    assert drawing._detail_xy(-corner, 0.0)[0] < dia_x < drawing._detail_xy(-(width - corner), 0.0)[0]
    assert dia_x < landing[0] - 0.001


def test_neck_dia_prints_one_line_over_the_crop() -> None:
    # Ø.20 at the title block's row: one value, no limits, no link.  Its
    # one-line block (~2.5 mm under its keep to 3.5 mm over it) hangs left of
    # its line over the crop, under the border.
    assert "FrontReliefDia" not in drawing.DIMENSION_SUFFIXES
    center, crop = drawing.DETAIL_CENTER, drawing.DETAIL_CROP_RADIUS
    x, y = drawing.DETAIL_KEEP["FrontReliefDia"]
    shoulder, top = y - 0.0025, y + 0.0035
    crop_top = center[1] + math.sqrt(crop**2 - (x - center[0]) ** 2)
    assert shoulder > crop_top + 0.001
    assert top <= 0.2667 - 0.001


def test_neck_detail_annotations_stay_clear_of_the_side_and_end_views() -> None:
    # The detail, its frame, label and kept texts sit left of the journal
    # Ø's witness line and over the journal's outline; the gear data stands
    # at the lower left, under the rear view (0.140) and over the border
    # (0.0127).
    journal_line = drawing.SIDE_KEEP["JournalDia"][0]
    journal_top = drawing._sheet_y(spec.JOURNAL_DIA / 2.0)
    center, crop = drawing.DETAIL_CENTER, drawing.DETAIL_CROP_RADIUS
    assert center[0] + crop < journal_line
    assert center[1] - crop > 0.193
    for x, y in drawing.DETAIL_KEEP.values():
        assert x < journal_line - 0.005 and y > journal_top + 0.005
    assert drawing.DETAIL_LABEL_XY[0] + 0.030 < center[0] - crop
    gear_top = drawing.GEAR_DATA_XY[1]
    lines = len(drawing.GEAR_DATA_NOTE.splitlines())
    assert gear_top < 0.140 - 0.010
    assert gear_top - lines * 1.4 * drawing.GEAR_DATA_CHAR_HEIGHT > 0.0127
    # Datum A stands on the journal's upper outline in the side view, right
    # of detail B's kept texts (their right ends ~0.100), left of the journal
    # Ø's line and under the detail's crop.
    pick_x, pick_y = drawing.DATUM_A_PICK
    symbol_x, symbol_y = drawing.DATUM_A_SYMBOL
    assert pick_y == pytest.approx(journal_top) and symbol_x == pick_x
    assert 0.100 + 0.010 < pick_x < journal_line - 0.010
    assert drawing.REAR_X < pick_x < drawing.PINION_REAR_X
    assert math.dist((symbol_x, symbol_y + 0.005), center) > crop + 0.003
    # The kept texts stand outside the crop.
    for name, keep in drawing.DETAIL_KEEP.items():
        assert math.dist(keep, center) > crop, name


def test_controlled_overall_runs_on_the_last_row_clear_of_the_gear_data() -> None:
    # Its rear witness line drops past the gear data block to the last row,
    # inside the border.
    x, y = drawing.SIDE_KEEP["OverallLength"]
    assert drawing.REAR_X - drawing.GEAR_DATA_RIGHT >= 0.003
    assert y == drawing._ROW_Y[5] + drawing._OVERALL_LIFT > 0.0127 + 0.005
    # Lifted 5 mm over VIEW C's span text, its text still reads apart from
    # the face width's block over it.
    face = drawing.text_box("FaceWidth")
    assert drawing.text_gap(drawing.text_box("OverallLength"), face) >= drawing.TEXT_SEPARATION
    assert drawing.REAR_X < x < drawing.TIP_X


def test_numbered_notes_stand_in_the_open_field_over_the_title_block() -> None:
    # Four notes (round 2 added the stations' and the neck's) no longer fit
    # under the gear data; at the gear data's height (~0.68 of it a
    # character, ~1.24 of it a line) they stand right of the overall's tip
    # witness line and the chamfer callout, under the tooth-space note (two
    # ~3.9 mm lines from its anchor), over the title block, inside the border.
    x, top = drawing.NOTES_XY
    lines = drawing.NOTES.splitlines()
    pitch = drawing.NOTE_LINE_PITCH_PER_HEIGHT * drawing.NOTES_CHAR_HEIGHT
    assert drawing.NOTES_CHAR_HEIGHT == drawing.GEAR_DATA_CHAR_HEIGHT
    assert x > drawing.TIP_X + 0.010
    assert top < drawing.TOOTHSPACE_NOTE_XY[1] - 2 * 0.0039 - 0.003
    bottom = top - len(lines) * pitch
    assert bottom > drawing.TITLE_BLOCK_TOP + 0.003
    right = x + max(map(len, lines)) * drawing.NOTE_CHAR_WIDTH_PER_HEIGHT * drawing.NOTES_CHAR_HEIGHT
    assert right < 0.4191 - 0.0127 - 0.001


def test_tooth_space_note_lands_low_right_away_from_the_span() -> None:
    # Baseline: from the upper right the note's leader crossed the span's
    # bisector and witness lines; the REFERENCE ROOT dimension is gone (the
    # root prints in the gear data).
    x, y = drawing.TOOTHSPACE_NOTE_XY
    assert drawing.TOOTH_SPACE_GAP_INDEX == 9
    assert y < drawing.FRONT_CENTER[1] - drawing.HALF_OD - 0.010
    assert x > drawing.TIP_X + 0.030 and x + 0.082 < 0.4191


def test_tip_chamfer_callout_ends_short_of_the_tooth_space_leader() -> None:
    # Farm run 20261031T205208603Z: the one-line callout ran [293.4, 357.3] mm
    # at y 140.9..144.5 and the note's leader, (329.3, 113.6) -> (342.1,
    # 150.2) mm, ran 3.78 mm through it.  Same character width, two lines.
    char_w = (0.3573 - 0.2934) / len("CHAMFER 45 DEG TO MINOR")
    lines = drawing.TIP_CHAMFER_NOTE.splitlines()
    assert " ".join(lines) == spec.TIP_CHAMFER_CALLOUT and len(lines) == 2
    right = drawing.CHAMFER_NOTE_XY[0] + max(map(len, lines)) * char_w
    (x0, y0), (x1, y1) = (0.3293, 0.1136), (0.3421, 0.1502)
    # The anchor is the text's top left; the leader leans right as it rises,
    # so its x at the callout's bottom row is the nearest it comes.
    bottom = drawing.CHAMFER_NOTE_XY[1] - len(lines) * 0.0045
    leader_x = x0 + (bottom - y0) * (x1 - x0) / (y1 - y0)
    assert right + 0.003 < leader_x
    # Negative control: the old single line reaches past the leader.
    assert drawing.CHAMFER_NOTE_XY[0] + 23 * char_w > leader_x


def _dia_block(name: str) -> tuple[float, float, float, float, float]:
    """(line x, left, right, bottom, top) of a vertical Ø text with all its
    rows, as the layout audit read it in run 20261130T103659311Z
    (drawing.TEXT_EXTENTS)."""
    box = drawing.text_box(name)
    return drawing.SIDE_KEEP[name][0], box.xmin, box.xmax, box.ymin, box.ymax


def test_vertical_dia_shoulders_cross_no_other_dia_line() -> None:
    # Run 20261031T205208603Z: the journal's shoulder (240.6 -> 136.3 mm at y
    # 182.2) crossed the core's and the relief's lines.  Every above callout
    # prints on one line; no Ø line rises through another's block, no two
    # blocks read as one callout, and the blocks stay clear of detail B and
    # the border.
    above = drawing.DIMENSION_CALLOUTS_ABOVE
    assert all("\n" not in text for text in above.values())
    names = ("JournalDia", "OutsideDia", "KnurlDia", "ReliefDia")
    blocks = {name: _dia_block(name) for name in names}
    assert drawing.KNURL_BLOCK == drawing.text_box("KnurlDia")
    feature_r = {
        "JournalDia": spec.JOURNAL_DIA,
        "OutsideDia": spec.OUTSIDE_DIA,
        "KnurlDia": spec.KNURL_DIA,
        "ReliefDia": spec.RELIEF_DIA,
    }
    for name, (line_x, _l, _r, bottom, _t) in blocks.items():
        line_bottom = drawing._sheet_y(feature_r[name] / 2.0)
        for other, (_x, left, right, o_bottom, o_top) in blocks.items():
            if other == name:
                continue
            crosses_x = left - 0.002 < line_x < right + 0.002
            crossed = crosses_x and o_bottom < bottom and o_top > line_bottom
            assert not crossed, (name, other)
    for a, b in itertools.combinations(names, 2):
        gap = drawing.text_gap(drawing.text_box(a), drawing.text_box(b))
        assert gap >= drawing.TEXT_SEPARATION, (a, b)
    center, crop = drawing.DETAIL_CENTER, drawing.DETAIL_CROP_RADIUS
    for _x, left, _r, _b, top in blocks.values():
        assert left > center[0] + crop + 0.002
        assert top < 0.2667 - 0.003
    # Negative control: run 20261130T103659311Z's relief, 18 mm over the
    # knurl, stood 3.20 mm off it, under a text height (the audit's
    # text-separation).
    knurl_y = drawing.SIDE_KEEP["KnurlDia"][1]
    run_relief = drawing.text_box(
        "ReliefDia", (drawing.SIDE_KEEP["ReliefDia"][0], knurl_y + 0.018)
    )
    run_gap = drawing.text_gap(run_relief, drawing.text_box("KnurlDia"))
    assert run_gap == pytest.approx(0.0032, abs=2e-4)  # extents rounded to 0.1 mm
    assert run_gap < drawing.TEXT_SEPARATION
    # The knurl's line rises from the knurl, the relief's from the relief,
    # 3 mm left of the thread callout's text.
    knurl_x = drawing.SIDE_KEEP["KnurlDia"][0]
    relief_x = drawing.SIDE_KEEP["ReliefDia"][0]
    assert drawing.NECK_X < knurl_x < drawing.KNURL_END_X
    assert drawing.KNURL_END_X < relief_x < drawing.THREAD_END_X
    assert relief_x < drawing.THREAD_NOTE_XY[0] - 0.003


def test_run_103659_journal_root_radius_clears_the_tip_dia() -> None:
    # Machinist review, run 20261130T103659311Z: "R.004 MAX" [167.9,
    # 179.6]..[191.1, 183.2] mm printed over the tip Ø's ".3533 -.0015" row
    # [178.3, 180.1]..[209.5, 183.7], their leader shoulders at 178.7 and
    # 179.2.  The tip Ø now climbs 7 mm: its block stands a text height
    # over the radius's, and its shoulder a text height over the radius's.
    tip, radius = drawing.text_box("OutsideDia"), drawing.text_box("JournalCornerRadius")
    assert drawing.text_gap(tip, radius) >= drawing.TEXT_SEPARATION
    assert tip.xmin < radius.xmax  # stacked, not side by side
    drop = drawing.SHOULDER_DROP
    tip_shoulder = drawing.SIDE_KEEP["OutsideDia"][1] - drop["OutsideDia"]
    radius_shoulder = drawing.SIDE_KEEP["JournalCornerRadius"][1] - drop["JournalCornerRadius"]
    assert tip_shoulder - radius_shoulder >= drawing.TEXT_SEPARATION
    # The radius keeps its place over the journal, under the tip Ø's block
    # and right of the journal Ø's, its leader short to the corner.
    journal_top = drawing._sheet_y(spec.JOURNAL_DIA / 2.0)
    assert radius.ymin > journal_top + 0.005
    assert radius.xmax < drawing.PINION_REAR_X
    # Negative control: the run's tip Ø on the journal's row overprinted it.
    run_tip = drawing.text_box(
        "OutsideDia", (drawing.SIDE_KEEP["OutsideDia"][0], drawing._DIA_ROW_Y0)
    )
    assert drawing.text_gap(run_tip, radius) < 0.0
    # The raised block still passes under the knurl's callout.
    assert drawing.text_gap(tip, drawing.KNURL_BLOCK) >= drawing.TEXT_SEPARATION


def test_run_233549_text_clears_the_border_lines_and_labels() -> None:
    # The neck Ø's one line hangs left of its keep at 2.75 mm a character
    # (36 characters read [7.0, 106.1] mm): it starts inside the border.
    char_w = (0.1061 - 0.0070) / 36
    keep_x = drawing.DETAIL_KEEP["FrontReliefDia"][0]
    text = f"\N{DIAMETER SIGN}{spec.inch_text(spec.FRONT_RELIEF_DIA, 2)}"
    assert text == "\N{DIAMETER SIGN}.20"
    assert keep_x - len(text) * char_w > 0.0127 + 0.005
    # The corner R's 23.5 mm text, centred on its keep, ends short of the
    # crop circle at its own height (run: the circle crossed its last letter).
    center, crop = drawing.DETAIL_CENTER, drawing.DETAIL_CROP_RADIUS
    x, y = drawing.DETAIL_KEEP["FrontCornerRadius"]
    low = y - 0.0019
    circle_x = center[0] - math.sqrt(crop**2 - (low - center[1]) ** 2)
    assert x + 0.01175 < circle_x - 0.002
    assert x - 0.01175 > 0.0127 + 0.005
    assert x + 0.004 + 0.01175 > circle_x - 0.002  # the run's keep
    # The mark's "B" (2 mm wide) stands between the face width's rear
    # witness line and the tooth-tip Ø's lower arrow, 2 mm clear of each.
    bx = drawing.PARENT_LETTER_XY[0]
    assert drawing.PINION_REAR_X + 0.002 < bx
    assert bx + 0.002 + 0.002 < drawing.SIDE_KEEP["OutsideDia"][0] - 0.0004 - 0.002


def test_run_004958_journal_finish_stands_clear() -> None:
    # The finish lands on the journal's lower outline, mid-right, where no
    # tooth, line or text is near (machinist review r5: in the end view it
    # landed where the journal circle meets the teeth).
    px, py = drawing.JOURNAL_FINISH_PICK
    assert py == pytest.approx(drawing._sheet_y(-spec.JOURNAL_DIA / 2.0))
    assert drawing.REAR_X < px < drawing.PINION_REAR_X
    # The symbol (V tip at its position, ~16.7 mm wide, text ~10.3 mm over
    # the tip; its leader runs 6.35 mm level toward the landing) stands
    # under the outline, right of the journal Ø's lower arrow and the
    # journal length's "(1.55)" and left of the pinion.
    sx, sy = drawing.JOURNAL_FINISH_SYMBOL
    assert sy + 0.0103 < py - 0.002
    assert sx - 0.0064 > drawing.SIDE_KEEP["JournalDia"][0] + 0.002
    assert sx - 0.0064 > drawing.SIDE_KEEP["JournalLength"][0] + 0.0085 + 0.002
    assert sx - 0.0022 + 0.0167 < drawing.PINION_REAR_X - 0.003


def _front_view_point(radius_mm: float, model_deg: float) -> tuple[float, float]:
    """Sheet point of a model point on F in the mirrored front end view."""
    cx, cy = drawing.FRONT_CENTER
    r = radius_mm * drawing._S / 1000.0
    angle = math.radians(model_deg)
    return cx - r * math.cos(angle), cy + r * math.sin(angle)


def test_run_035809_tooth_edge_note_lands_on_a_tooth() -> None:
    # Machinist review r8: the edge-break note sat in a free block; it now
    # leaders to a tooth tip in the front end view.
    pitch = 360.0 / spec.TEETH
    tooth_deg = drawing.TOOTH_EDGE_TOOTH * pitch
    gap_deg = (0.5 + drawing.TOOTH_SPACE_GAP_INDEX) * pitch  # the toothspace gap
    assert (tooth_deg - gap_deg) % pitch == pytest.approx(pitch / 2)
    tip = _front_view_point(spec.OUTSIDE_DIA / 2.0, tooth_deg)
    cx, cy = drawing.FRONT_CENTER
    # Upper right, clear of the centre mark's arms (to 13.6 mm out).
    assert tip[0] > cx + 0.005 and tip[1] > cy + 0.010
    char_w, pitch_y = 0.0026, 0.0045
    lines = drawing.TOOTH_EDGE_NOTE.splitlines()
    x, top = drawing.TOOTH_EDGE_NOTE_XY
    bottom = top - len(lines) * pitch_y
    iso_bottom = 0.2025  # run 20261101T035809796Z's isometric outline
    # The anchor is 1 mm over the first line's 3.5 mm letters.
    assert top - 0.001 < iso_bottom - 0.003
    assert x + max(map(len, lines)) * char_w < 0.4191 - 0.005
    assert bottom > tip[1] + 0.010 and x > tip[0]


def test_view_c_arrow_points_at_the_stud_tip_in_the_open_field() -> None:
    # Rule 9: the removed enlarged view is VIEW C, named by a viewing arrow
    # on its parent; the letter is the label's, and neither A (datum) nor B
    # (detail).
    assert drawing.ENLARGED_LABEL_TEXT.splitlines()[0] == f"VIEW {drawing.ENLARGED_LETTER}"
    assert drawing.ENLARGED_LETTER not in {"A", drawing.DETAIL_LETTER}
    # The tip face reaches the thread's basic minor radius; the arrow lands
    # on it, over the axis.
    assert 0.0 < drawing.VIEW_ARROW_FACE_RADIUS_MM < spec.THREAD_BASIC_MINOR / 2.0
    tip_x = drawing.TIP_X + drawing.VIEW_ARROW_TIP_GAP
    letter_right = tip_x + drawing.VIEW_ARROW_LENGTH + 0.004
    # The letter stands short of the front end view's teeth.
    assert letter_right < drawing.FRONT_CENTER[0] - drawing.HALF_OD - 0.003


@pytest.mark.parametrize("readback, ok", [("A\r\nB LAST", True), ("A", False), ("", False)])
def test_sheet_note_reads_back_its_last_line(monkeypatch, readback, ok) -> None:
    note = SimpleNamespace(
        GetAnnotation=lambda: annotation,
        GetText=lambda: readback,
    )
    annotation = SimpleNamespace(
        GetTextFormat=lambda _i: SimpleNamespace(CharHeight=0.0035),
        SetTextFormat=lambda _i, _d, _f: True,
    )
    monkeypatch.setattr(drawing, "add_note", lambda _adapter, _text, _x, _y: note)
    monkeypatch.setattr(drawing, "_early_bound", lambda obj, _iface: obj)
    call = lambda: drawing._add_sheet_note(  # noqa: E731
        object(), "A\nB LAST", (0.0, 0.0), char_height=0.0025, label="notes"
    )
    if ok:
        call()
    else:
        with pytest.raises(RuntimeError, match="reads back"):
            call()


def test_run_035809_detail_b_width_stands_clear() -> None:
    # The neck width prints its value and the knurl-length link on one
    # dimension line under the crop, left of F's witness line and over the
    # rear view (round 6 measures: text keep - 1.9 to + 1.5 mm, line keep
    # - 2.8 mm).
    char_w = 0.0026
    center, crop = drawing.DETAIL_CENTER, drawing.DETAIL_CROP_RADIUS
    wx, wy = drawing.DETAIL_KEEP["FrontReliefWidth"]
    assert "FrontReliefWidth" not in drawing.DIMENSION_CALLOUTS_BELOW
    assert drawing.DIMENSION_SUFFIXES["FrontReliefWidth"] == f" {drawing.KNURL_LENGTH_LINK}"
    text = spec.inch_text(spec.FRONT_RELIEF_WIDTH, 3) + drawing.DIMENSION_SUFFIXES["FrontReliefWidth"]
    assert text == ".030 SEE NOTE 2"
    half = len(text) * char_w / 2
    width_line, width_top = wy - 0.0028, wy + 0.0015
    assert drawing.DETAIL_TEXT_WIDTH_BOX == pytest.approx((wx - half, width_line, wx + half, width_top))
    assert wx + half <= drawing._F_DETAIL_X - 0.003
    assert math.dist((wx + half, width_top), center) >= crop + 0.003
    assert width_line > drawing.END_CENTER[1] + drawing.HALF_OD + 0.005
    assert wx - half > 0.0127 + 0.005
    # Under the detail label's two rows.
    assert width_top < drawing.DETAIL_LABEL_XY[1] - 2 * 0.0045 - 0.003



def test_root_profile_is_a_hidden_front_plane_circle_at_the_printed_min(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seat = stub_seat(monkeypatch, part, keep=("_root_profile",))
    seat.check.side_effect = lambda _label, result: result
    seat.define_circle.return_value = "Circle1"
    adapter = offline_adapter()
    part._root_profile(adapter)

    # On F, where the straight gaps' floors show in the view from the tip;
    # construction only, driven by its own RootDia global.
    assert seat._create_sketch.call_args.args[1] == "Front"
    circle = seat.define_circle.call_args
    assert circle.args[1:4] == (0.0, 0.0, spec.ROOT_DIA_MIN / 2.0)
    assert circle.kwargs["names"] == (None, None, "RootDia")
    assert circle.kwargs["drives"] == (None, None, '"RootDia"')
    assert seat._as_construction.call_args.args[1] == "Circle1"
    names = [name for name, _args, _kwargs in seat.mock_calls]
    assert names.index("name_last_feature") < names.index("blank_reference_sketches")
    assert seat.name_last_feature.call_args.args[1] == "RootProfile"
    assert seat.blank_reference_sketches.call_args.args[1] == ("RootProfile",)


def test_enlarged_view_fits_the_lower_left_field() -> None:
    # Under the (70.74) row's line, left of the title block (x 216 mm) and
    # inside the border (12.7 mm), with the label clear of the gear.
    cx, cy = drawing.ENLARGED_CENTER
    r = drawing.ENLARGED_HALF_OD
    assert r == pytest.approx(spec.OUTSIDE_DIA * 4 / 2000.0)
    overall_y = drawing.SIDE_KEEP["OverallLength"][1]
    assert cy + r < overall_y - 0.015
    assert cy - r > 0.0127 + 0.002
    assert cx + r < 0.216 - 0.020
    label_x, label_top = drawing.ENLARGED_LABEL_XY
    label_width = max(map(len, drawing.ENLARGED_LABEL_TEXT.splitlines())) * 0.0026
    assert label_x + label_width < cx - r - 0.010
    assert label_top < overall_y - 0.020
    assert drawing.ENLARGED_LABEL_TEXT.endswith("SCALE 4 : 1")


def test_enlarged_span_stands_out_along_its_bisector_past_the_tips() -> None:
    # The span's anvils straddle two teeth about a gap pair's bisector
    # (model 36 deg); the mirrored view prints it at 144 deg.
    bisector = drawing.SPAN_BISECTOR_SHEET_RAD
    assert math.degrees(bisector) == pytest.approx(144.0)
    cx, cy = drawing.ENLARGED_CENTER
    x, y = drawing.ENLARGED_KEEP["ToothSpan"]
    out = (x - cx) * math.cos(bisector) + (y - cy) * math.sin(bisector)
    along = (x - cx) * math.sin(bisector) - (y - cy) * math.cos(bisector)
    assert out == pytest.approx(0.026)
    assert out > drawing.ENLARGED_HALF_OD + 0.005
    # The text stands up and right, past the end of the bisector's
    # construction line (2 blank radii out) and over the tooth tips.
    assert along > 0.010
    box = drawing.SPAN_TEXT_BOX
    assert box == drawing._span_box(drawing.SPAN_TEXT_EXTENT)
    bisector_end = spec.OUTSIDE_DIA * drawing._ES / 1000.0  # two blank radii
    assert box.ymin > cy + bisector_end * math.sin(bisector) + 0.002
    assert box.ymin > cy + drawing.ENLARGED_HALF_OD + 0.005
    assert box.xmax < 0.216 - 0.010  # left of the title block


def test_run_103659_centre_mark_clears_the_span_text() -> None:
    # Machinist review, run 20261130T103659311Z: VIEW C's centre mark ran
    # its vertical line (x 160.0, to 58.8 mm) up through the "A" of the
    # span's "SEE GEAR DATA" row (57.1-60.7 mm, x 132.3-167.3).  The row now
    # stands a half text height over the line's end; the overall's
    # dimension line, lifted with its text, stands that far over the block,
    # and the two texts no longer read as one callout (3.00 mm apart there).
    cx, cy = drawing.ENLARGED_CENTER
    mark_top = cy + drawing.ENLARGED_CENTRE_MARK_REACH
    assert mark_top == pytest.approx(0.0588)
    row = drawing.SPAN_LAST_ROW_BOX
    assert row.xmin < cx < row.xmax  # the row still straddles the line...
    assert row.ymin - mark_top >= drawing.TEXT_CLEARANCE  # ...over its end
    overall_line = drawing.SIDE_KEEP["OverallLength"][1] - drawing.OVERALL_LINE_DROP
    assert overall_line - drawing.SPAN_TEXT_BOX.ymax >= drawing.TEXT_CLEARANCE
    overall = drawing.text_box("OverallLength")
    assert drawing.text_gap(drawing.SPAN_TEXT_BOX, overall) >= drawing.TEXT_SEPARATION
    # Negative control: the run's 18.5 mm along put the row on the line.
    bisector = drawing.SPAN_BISECTOR_SHEET_RAD
    run_keep = (
        cx + 0.026 * math.cos(bisector) + 0.0185 * math.sin(bisector),
        cy + 0.026 * math.sin(bisector) - 0.0185 * math.cos(bisector),
    )
    assert run_keep == pytest.approx((0.14984, 0.06625), abs=1e-4)
    run_row_bottom = run_keep[1] + drawing.SPAN_LAST_ROW_EXTENT[1]
    assert run_row_bottom < mark_top


def test_enlarged_root_leader_runs_out_along_a_gap_bisector() -> None:
    # Its arrow lands on a gap floor (gaps centre on GAP_AZIMUTH_DEG + k
    # pitches): the leader runs from the shoulder under the text's right
    # end toward the axis.
    cx, cy = drawing.ENLARGED_CENTER
    x, y = drawing.ENLARGED_KEEP["RootDia"]
    pitch = 360.0 / spec.TEETH
    dx, dy = drawing.ROOT_SHOULDER_FROM_TEXT
    sheet_deg = math.degrees(math.atan2(y + dy - cy, x + dx - cx)) % 360.0
    model_deg = (180.0 - sheet_deg) % 360.0
    offset = (model_deg - spec.GAP_AZIMUTH_DEG) % pitch
    assert min(offset, pitch - offset) < 2.0
    # Lower left, past the tips.  Its one-line text, 63.1 mm wide in run
    # 20261101T210436532Z, is centred on its point (there it ran into the
    # teeth): it ends 10 mm left of the gear, inside the border, under the
    # label.
    assert math.hypot(x - cx, y - cy) > drawing.ENLARGED_HALF_OD + 0.010
    assert x < cx and y < cy
    half_text = 0.0631 / 2.0
    assert x + half_text < cx - drawing.ENLARGED_HALF_OD - 0.005
    assert x - half_text > 0.0127 + 0.005
    assert y - 0.002 > 0.0127 + 0.005
    assert y + 0.003 < drawing.ENLARGED_LABEL_XY[1] - 2 * 0.0045


class _BuildRecorder:
    """Stand-ins for every seat-touching call ``drawing.build`` makes,
    recording each call's name and its view in the order build makes them."""

    def __init__(self, monkeypatch, tmp_path) -> None:
        self.calls: list[tuple[str, object]] = []
        self.made: dict[str, list[tuple[tuple, dict]]] = {}
        self.frame_views: list[object] = []
        source = tmp_path / "pd-transgear-knob-shaft.SLDPRT"
        source.write_bytes(b"")
        monkeypatch.setattr(drawing, "SOURCE", source)
        self.views: dict[str, SimpleNamespace] = {}
        self.detail = SimpleNamespace(name="detail", ReferencedDocument=object())
        self.enlarged = SimpleNamespace(name="enlarged", ReferencedDocument=object())
        self.keeps: dict[str, dict[str, tuple[float, float]]] = {}
        for name in (
            "check", "require_source_control", "stamp_drawing_summary",
            "set_hidden_lines_removed", "set_dimension_callouts",
            "assert_imported_precision", "add_view_centerline", "add_attached_note",
            "add_surface_finish", "add_datum_feature", "add_feature_control_frame",
            "add_toothspace_callout", "_mark_detail_on_side", "_label_views",
            "_add_sheet_note", "_add_view_arrow", "visible_circle_edge",
            "_set_dimension_suffixes", "_assert_part_callouts", "set_reference_dimension",
            "_require_saved_rear_tap", "_add_rear_tap_callout", "remove_notes_matching",
        ):
            monkeypatch.setattr(drawing, name, self._recorder(name))
        monkeypatch.setattr(drawing, "_early_bound", lambda obj, _iface: obj)
        # Each stand-in annotation is its dimension's name.
        monkeypatch.setattr(drawing, "dimension_name", lambda _adapter, annotation: annotation)
        monkeypatch.setattr(
            drawing, "read_required_properties",
            lambda _model, wanted, *, required: {key: key for key in wanted},
        )
        monkeypatch.setattr(
            drawing, "new_project_drawing", lambda *_a, **_k: (object(), object())
        )
        monkeypatch.setattr(drawing, "place_view", self._place)
        monkeypatch.setattr(drawing, "_placed_detail_view", self._placed_detail)
        monkeypatch.setattr(drawing, "_placed_enlarged_view", self._placed_enlarged)
        monkeypatch.setattr(drawing, "_dimension_then_crop_detail", self._crop_detail)
        monkeypatch.setattr(drawing, "curate_view_dimensions", self._curate)
        monkeypatch.setattr(
            drawing, "resolve_faces", lambda _model, requests: {key: key for key in requests}
        )
        # A projected model point reads back as its own (x, y), in metres.
        monkeypatch.setattr(
            drawing,
            "model_point_in_view",
            lambda _adapter, _view, point, *, label: (point[0], point[1]),
        )
        monkeypatch.setattr(drawing, "finalize_drawing", self._finalize)
        self.adapter = SimpleNamespace(currentModel=object(), open_model=self._open)

    def _recorder(self, name: str):
        def record(*args, **kwargs):
            view = next(
                (arg.name for arg in args if hasattr(arg, "ReferencedDocument")), None
            )
            self.calls.append((name, kwargs.get("label") or view))
            self.made.setdefault(name, []).append((args, kwargs))
            if name == "add_feature_control_frame":
                self.frame_views.append(view)
            return True

        return record

    def _open(self, _path):
        return True

    def _place(self, _adapter, _source, orientation, _x, _y, *, scale):
        view = SimpleNamespace(name=orientation, ReferencedDocument=object())
        self.views[orientation] = view
        return view

    def _placed_detail(self, _adapter):
        self.calls.append(("_placed_detail_view", None))
        return self.detail

    def _placed_enlarged(self, _adapter):
        self.calls.append(("_placed_enlarged_view", None))
        return self.enlarged

    def _crop_detail(self, _adapter, view):
        self.calls.append(("_dimension_then_crop_detail", view.name))
        return list(drawing.DETAIL_KEEP)

    def _curate(self, _adapter, view, *, keep, view_label, dimensions_by_feature):
        self.calls.append(("curate_view_dimensions", view_label))
        self.keeps[view_label] = keep
        return list(keep)

    def _finalize(self, *_args, **_kwargs):
        self.calls.append(("finalize_drawing", None))
        return {}

    def index(self, name: str, view=None) -> int:
        return next(
            i for i, (called, which) in enumerate(self.calls)
            if called == name and (view is None or which == view)
        )


def test_build_takes_its_controls_and_callouts_from_the_spec(monkeypatch, tmp_path) -> None:
    # Run 10: a silhouette hit-test on the 0.3 mm neck floor took a
    # neighbour; each frame now lands on its resolved source FACE.

    seat = _BuildRecorder(monkeypatch, tmp_path)
    drawing.build(seat.adapter)
    for (_args, kwargs) in seat.made["add_feature_control_frame"]:
        key = kwargs["label"]
        assert kwargs["entity_type"] == "FACE" and kwargs["entity"] == key
        assert kwargs["leader_attach_xy"] == drawing.CONTROL_ATTACHMENTS[key][0]
    ((_args, callout),) = seat.made["add_toothspace_callout"]
    assert callout["profile"] is spec.STOCK_PROFILE
    assert callout["actual_pin_diameter_mm"] == spec.TOOTH_SPACE_GAUGE_PIN_DIA_MM
    pitch = 2.0 * math.pi / spec.TEETH
    gap = math.pi / spec.TEETH + drawing.TOOTH_SPACE_GAP_INDEX * pitch
    assert callout["rotate_rad"] == pytest.approx(gap)
    assert callout["axial_station_mm"] == 0.0
    ((control, _kwargs),) = seat.made["require_source_control"]
    assert control == (spec.TOOTH_SPACE_CALLOUT_PROPERTY, spec.TOOTH_SPACE_CALLOUT)
    # The GEAR DATA block with its matched-fit backlash row, then the
    # numbered notes.
    notes = [(args[1], args[2]) for args, _kwargs in seat.made["_add_sheet_note"]]
    assert notes == [
        (drawing.GEAR_DATA_NOTE, drawing.GEAR_DATA_XY),
        (drawing.NOTES, drawing.NOTES_XY),
    ]
    # Mate callouts above the vertical Ø texts, below the horizontal ones.
    made = seat.made
    callouts = {
        kwargs["location"]: args[2] for args, kwargs in made["set_dimension_callouts"]
    }
    assert callouts == {
        "above": drawing.DIMENSION_CALLOUTS_ABOVE,
        "below": drawing.DIMENSION_CALLOUTS_BELOW,
    }
    references = {
        args[1]: kwargs["diameter"] for args, kwargs in made["set_reference_dimension"]
    }
    assert references == drawing.REFERENCE_DIMENSIONS
    # The knurl's part-authored callout and REF form are read back after the
    # sheet's own text; the front end view takes no dimension.
    assert seat.index("_assert_part_callouts") > seat.index("_set_dimension_suffixes")
    assert set(seat.keeps) == {"enlarged gear end", "side"}
    # The thread and the tip chamfer each carry one attached callout; the
    # edge-break note leads to a tooth tip in the front end view.
    attached = seat.made["add_attached_note"]
    texts = [kwargs["text"] for _args, kwargs in attached]
    assert texts == [
        spec.THREAD_CALLOUT,
        drawing.TIP_CHAMFER_NOTE,
        drawing.TOOTH_EDGE_NOTE,
    ]
    tooth_args, tooth = attached[2]
    assert tooth_args[1].name == "*Back"
    angle = drawing.TOOTH_EDGE_TOOTH * 2.0 * math.pi / spec.TEETH
    tip_r = spec.OUTSIDE_DIA / 2000.0
    tip = (tip_r * math.cos(angle), tip_r * math.sin(angle))
    assert tooth["entity_xy"] == pytest.approx(tip)
    assert tooth["note_xy"] == drawing.TOOTH_EDGE_NOTE_XY
    # The journal's finish attaches to the journal's controlled model FACE
    # (resolved on the part, not a hit-tested silhouette: farm r5 re-solved
    # one onto another face), its leader landing on the side view's lower
    # outline, not on the end view's circle among the teeth.
    [(finish_args, finish)] = seat.made["add_surface_finish"]
    assert finish["label"] == "journal finish"
    assert finish_args[1].name == "*Right"
    assert finish["entity_type"] == "FACE"
    assert finish["entity"] == "journal"
    assert "edge_xy" not in finish
    assert finish["leader_attach_xy"] == drawing.JOURNAL_FINISH_PICK
    # The rear tap's native callout goes on the rear view (*Front), after the
    # saved source proves its RearTap; its automatic label is swept.
    [(tap_args, _tap)] = seat.made["_add_rear_tap_callout"]
    assert tap_args[1].name == "*Front"
    assert seat.made["_require_saved_rear_tap"]
    [(sweep_args, _sweep)] = seat.made["remove_notes_matching"]
    assert sweep_args[1] == drawing.TAPPED_HOLE_NOTE


def test_build_threads_the_stud_cosmetically_and_authors_the_knurl_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # #3902: the 1/4-20 is a native cosmetic thread from the tip chamfer's
    # major edge back to the relief, added once the source oracle holds and
    # proved to cut nothing; the knurl's REF form and callout are authored
    # after the part's other dimension text.
    seat = stub_seat(monkeypatch, part)
    seat.wizard_holes.return_value = SimpleNamespace(
        depth_mm=spec.REAR_TAP_DRILL_DEPTH, hole_dia_mm=spec.REAR_TAP_DRILL_DIA,
        placement_drive_jobs=[],
    )
    seat.name_dimensions.return_value = ["Offset"]
    adapter = offline_adapter()
    seat.attach_mock(adapter, "adapter")
    part.build(adapter)

    names = [name for name, _args, _kwargs in seat.mock_calls]
    globals_ = [args[1] for name, args, _kwargs in seat.mock_calls if name == "set_global"]
    assert globals_ == [
        "FaceWidth", "OutsideDia", "RootDia", "KnurlDia", "KnurlFront", "FrontReliefDia",
        "FrontReliefWidth", "FrontCornerRadius", "JournalCornerRadius", "ReliefDia",
        "PlainCore", "ThreadBlankDia", "TipStation", "TipChamfer", "JournalDia",
        "JournalLength", "RearChamferSize",
    ]
    checks = [
        (args[1], args[2:4]) for name, args, _kwargs in seat.mock_calls
        if name == "_native_volume_check"
    ]
    labels = [label for label, _bounds in checks]
    oracle = labels.index("complete finite-stock shaft source oracle")
    assert labels[oracle + 1] == "cosmetic thread cuts nothing"
    assert checks[oracle + 1][1] == spec.expected_volume_bounds_mm3()
    check_at = [k for k, name in enumerate(names) if name == "_native_volume_check"]
    thread_at = names.index("adapter.add_thread")
    assert check_at[oracle] < names.index("adapter._zoom_to_fit") < thread_at
    assert thread_at < check_at[oracle + 1]
    (params,) = adapter.add_thread.call_args.args
    assert params.edge_point == [0.0, spec.THREAD_BLANK_DIA / 2.0, spec.TIP_Z + spec.TIP_CHAMFER]
    assert (params.standard, params.size, params.end_type) == ("ansi_inch", "1/4-20", "blind")
    assert params.depth == pytest.approx(spec.THREAD_END_FROM_TIP - spec.TIP_CHAMFER)
    assert names.index("_apply_corner_limits") < names.index("_knurl_dia_reference")
    assert (
        names.index("set_dimension_prefix") < names.index("_knurl_dia_reference")
        < names.index("apply_material")
    )


def test_knurl_reference_and_callout_are_authored_on_the_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seat = stub_seat(monkeypatch, part, keep=("_knurl_dia_reference",))
    texts: dict[int, str] = {}
    display = MagicMock()
    display.SetText.side_effect = lambda slot, text: texts.__setitem__(slot, text)
    # SolidWorks reads multi-line text back with CRLF.
    display.GetText.side_effect = lambda slot: texts.get(slot, "").replace("\n", "\r\n")
    dimension = MagicMock(SystemValue=spec.KNURL_DIA / 1000.0)
    seat._named_dimension.return_value = (display, dimension)
    seat._early_bound.side_effect = lambda obj, _iface: obj
    part._knurl_dia_reference(offline_adapter())

    assert seat._named_dimension.call_args.args[1:] == ("StudProfile", "KnurlDia")
    assert dimension.Tolerance.Type == 0
    assert texts == {
        1: spec.KNURL_DIA_TEXT_PREFIX,
        2: spec.KNURL_DIA_TEXT_SUFFIX,
        4: spec.KNURL_CALLOUT,
    }
    # A moved crest envelope, or text that did not persist, refuses.
    dimension.SystemValue = (spec.KNURL_DIA + 0.01) / 1000.0
    with pytest.raises(RuntimeError, match="KnurlDia"):
        part._knurl_dia_reference(offline_adapter())
    dimension.SystemValue = spec.KNURL_DIA / 1000.0
    display.SetText.side_effect = None
    texts.clear()
    with pytest.raises(RuntimeError, match="did not persist"):
        part._knurl_dia_reference(offline_adapter())


# The stock-gear part builds, run offline with their seat stubbed
# (_test_stubbed_build): what each authors, in what order, checked on the
# recorded calls of the real functions.


@pytest.mark.parametrize(
    ("module_name", "volume_check", "pattern", "cut_depth", "cut_drive"),
    [
        (
            "build_pd_transgear_knob_shaft", "_native_volume_check", "pattern_stock_feature",
            "FACE_WIDTH", '"FaceWidth"',
        ),
        (
            "build_pd_transgear_feed_pinion", "check_one_solid_body_volume", "pattern_about_z",
            "FULL_DEPTH", '"FullDepth"',
        ),
    ],
)
def test_straight_stock_pass_bosses_the_blank_then_cuts_one_patterned_gap(
    monkeypatch: pytest.MonkeyPatch, module_name: str, volume_check: str, pattern: str,
    cut_depth: str, cut_drive: str,
) -> None:
    module = importlib.import_module(module_name)
    seat = stub_seat(monkeypatch, module, keep=("_straight_stock_gaps",))
    seat.placed_ground_curve.side_effect = (
        lambda _adapter, _segment, _phase: f"Curve{seat.placed_ground_curve.call_count}"
    )
    seat.name_last_feature.side_effect = lambda _adapter, name: name
    adapter = offline_adapter()
    seat.attach_mock(adapter, "adapter")
    jobs: list[tuple[object, str]] = []
    module._straight_stock_gaps(adapter, jobs)

    watched = {
        "ensure_fully_defined", "adapter.exit_sketch", "adapter.create_extrusion",
        "adapter.create_cut_extrude", volume_check, "placed_ground_curve", pattern,
    }
    order = [name for name, _args, _kwargs in seat.mock_calls if name in watched]
    order = [name for k, name in enumerate(order) if k == 0 or name != order[k - 1]]
    assert order == [
        "ensure_fully_defined", "adapter.exit_sketch", "adapter.create_extrusion",
        volume_check,
        "placed_ground_curve", "ensure_fully_defined", "adapter.exit_sketch",
        "adapter.create_cut_extrude", volume_check,
        pattern, volume_check,
    ]
    # The gap is the stock profile's native segments in cut order, each
    # FIXed as created, at clearance past the blank.
    profile = module.STOCK_PROFILE
    segments = [placed.args[1] for placed in seat.placed_ground_curve.call_args_list]
    assert segments == list(
        profile.cut_order_native_segments(clearance_radius_mm=profile.blank_radius_mm + 1.0)
    )
    curves = [f"Curve{k}" for k in range(1, len(segments) + 1)]
    assert seat.ensure_fully_defined.call_args_list[1].kwargs["fix_entities"] == curves
    # A blind boss of the face width, then a blind cut (the knob's through
    # the whole face, #2034; the feed pinion's to its full depth), both from
    # the sketch plane (F): one direction, solid, merged, each result checked.
    boss = adapter.create_extrusion.call_args.args[0]
    cut = adapter.create_cut_extrude.call_args.args[0]
    assert (boss.depth, cut.depth) == (module.FACE_WIDTH, getattr(module, cut_depth))
    assert jobs[-1][1] == cut_drive
    for feature in (boss, cut):
        assert feature.end_condition == "Blind"
        assert feature.start_offset == 0.0
        assert not (feature.reverse_direction or feature.both_directions or feature.thin_feature)
        assert feature.merge_result
    checked = [id(call.args[1]) for call in seat.check.call_args_list]
    assert id(adapter.create_extrusion.return_value) in checked
    assert id(adapter.create_cut_extrude.return_value) in checked
    # One pattern of the cut gap seed, one instance per tooth.
    names = [name for name, _args, _kwargs in seat.mock_calls]
    cut_at = names.index("adapter.create_cut_extrude")
    seed = next(
        args[1] for name, args, _kwargs in seat.mock_calls[cut_at:]
        if name == "name_last_feature"
    )
    (patterned,) = getattr(seat, pattern).call_args_list
    assert patterned.args[1] == seed
    assert patterned.args[2] == module.TEETH


def test_neck_corners_are_equal_tangent_quarter_arcs_with_a_radial_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seat = stub_seat(monkeypatch, part, keep=("_stud_profile",))
    arcs: list[tuple[str, tuple[float, ...]]] = []

    def native_arc(_adapter, _label, *points):
        arcs.append((f"Arc{len(arcs) + 1}", points))
        return arcs[-1][0]

    seat._native_arc.side_effect = native_arc
    adapter = offline_adapter()
    part._stud_profile(adapter)

    radius = part.FRONT_CORNER_RADIUS
    assert len(arcs) == 2
    for _name, (cx, cy, sx, sy, ex, ey) in arcs:
        assert math.dist((cx, cy), (sx, sy)) == pytest.approx(radius)
        assert math.dist((cx, cy), (ex, ey)) == pytest.approx(radius)
        assert math.dist((sx, sy), (ex, ey)) == pytest.approx(radius * math.sqrt(2.0))
        assert min(sy, ey) == pytest.approx(part._R_NECK)
    front, knurl = (name for name, _points in arcs)
    constraints = [call.args for call in adapter.add_sketch_constraint.call_args_list]
    for arc in (front, knurl):
        assert sum(1 for c in constraints if arc in c[:2] and c[2] == "tangent") == 2
    assert (front, knurl, "equal") in constraints
    # The overall witness hangs off the tip face's top corner.
    assert any(c[2] == "coincident" and str(c[1]).endswith(".end") for c in constraints)
    dimensions = [call.args for call in adapter.add_sketch_dimension.call_args_list]
    assert (front, None, "radial", radius) in dimensions

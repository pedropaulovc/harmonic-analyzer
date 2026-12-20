"""Offline contracts for the transgear drive collar (MHA-PD-22) and its drawing."""

from __future__ import annotations

import importlib.util
import math
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

import _config
import build_pd_transgear_drive_collar as part
import draw_pd_transgear_drive_collar as drawing
import pd_paper_drive_assembly_steps as steps
import pd_transgear_drive_collar_spec as spec
import pd_transgear_knob_shaft_spec as shaft
import pd_transgear_thumbnut_spec as nut
import _sprocket_seat_geometry as removable
from _assembly_contract import assembly_contract
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES, DrawingLayout
from _printed_tolerance import printed_band_mm

# Default-format note text, measured on r743-rocker-fix3's render, as
# test_paper_drive_assembly_drawing and test_channel_assembly_drawing use them.
NOTE_CHAR_WIDTH = 0.00276
NOTE_LINE_PITCH = 0.0045
BORDER = 0.0127
# This sheet's dimension text, measured on the r4/r5 renders
# (20261111T234324465Z, snapshot 673d5e6c7a0d): callout rows print 2.58-2.76
# mm a character ("CREST DRIVES MHA-PD-08" 56.7 mm, "PERMANENT PAIR" 38.6
# mm) and ".118 ±.002" 22.6 mm; a vertical dimension's outside text block ends
# at its dimension line.  The end view's drawn outline stands 5.6 mm outside
# its O.D.; its 2X dowel callout's longest row is centred on its text point.
DIM_CHAR_WIDTH = 0.00266
CENTRE_TEXT_WIDTH = 0.0226
END_VIEW_RIGHT = drawing.END_CENTER[0] + drawing.HALF_OD + 0.0056


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-drive-collar.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-drive-collar.pdf")
    assert drawing.PNG.as_posix().endswith("/png/pd-transgear-drive-collar_drawing.png")
    row = DRAWINGS_BY_NAME["pd_transgear_drive_collar"]
    assert row.script == Path(drawing.__file__).resolve()
    assert row.layout is DrawingLayout.LANDSCAPE
    assert row.artifact_stem == part.PART_NAME
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_prints_in_exactly_one_view() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    views = (drawing.END_KEEP, drawing.SIDE_KEEP, drawing.DETAIL_KEEP)
    assert set().union(*map(set, views)) == marked
    assert sum(map(len, views)) == len(marked)
    kept = set().union(*map(set, views))
    assert set(drawing.DIMENSION_CALLOUTS_BELOW) <= kept
    assert not hasattr(drawing, "DIMENSION_CALLOUTS_ABOVE")


def test_turned_diameters_and_lengths_print_on_the_side_view() -> None:
    # drawing-guidelines.md rule 11 (turned parts read like the lathe): the turned outline and fitted lengths print on the axial cut.
    body = spec.DRAWING_DIMENSIONS["BodyProfile"]
    assert body == {
        "CollarDia",
        "CollarLength",
        "PilotDia",
        "PilotLength",
        "UndercutDia",
        "UndercutWidth",
        "UndercutCornerR",
    }
    # The undercut's width and seat corner print in detail B (10:1), its
    # Ø on the section (owner ruling (Pedro), 2026-11-29, option A).
    assert body - set(drawing.SIDE_KEEP) == {"UndercutWidth", "UndercutCornerR"}
    assert set(drawing.DETAIL_KEEP) == {"UndercutWidth", "UndercutCornerR"}
    assert spec.OVERALL_LENGTH == pytest.approx(spec.LENGTH + spec.PILOT_LENGTH)
    # Both lengths share one row under the section; the native "SECTION A-A"
    # caption is moved under the row's dimension line (machinist review of
    # bcdc09b35: the line struck "SECTION"); the overall reads above.
    rows = {drawing.SIDE_KEEP[n][1] for n in ("CollarLength", "PilotLength")}
    assert len(rows) == 1
    (row,) = rows
    view_bottom = drawing.SIDE_CENTER[1] - drawing.HALF_OD
    assert view_bottom - 0.016 < row < view_bottom
    assert drawing.SECTION_CAPTION_XY[1] < row - 0.012
    assert drawing.SECTION_CAPTION_XY[1] - 0.015 > drawing.NOTES_XY[1]
    assert drawing.OVERALL_TEXT_XY[1] > drawing.SIDE_CENTER[1] + drawing.HALF_OD
    # The pilot's length text stands right of its own short span.
    assert drawing.SIDE_KEEP["PilotLength"][0] > drawing._PILOT_X + 0.0145
    # Both diameters read right of the pilot face, the O.D. outboard.
    assert drawing.SIDE_KEEP["CollarDia"][0] > drawing.SIDE_KEEP["PilotDia"][0] + 0.026
    # The O.D.'s widest row starts 2 mm right of the end of the pilot's
    # upper extension line (its dimension line plus a 2 mm overshoot).
    od_half = len("CLEARS CHAIN MHA-SH-VN-50") * DIM_CHAR_WIDTH / 2.0
    pilot_witness_end = drawing.SIDE_KEEP["PilotDia"][0] + 0.002
    assert drawing.SIDE_KEEP["CollarDia"][0] - od_half > pilot_witness_end + 0.0018
    assert drawing.SIDE_KEEP["PilotDia"][0] > drawing._PILOT_X


def _segments_cross(a, b, c, d) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _through_centre(text, centre, radius):
    """A SolidWorks diameter leader: text to the far rim through the centre."""
    angle = math.atan2(text[1] - centre[1], text[0] - centre[0])
    return text, (centre[0] - radius * math.cos(angle), centre[1] - radius * math.sin(angle))


def _clearance(segment, point) -> float:
    (x0, y0), (x1, y1) = segment
    t = ((point[0] - x0) * (x1 - x0) + (point[1] - y0) * (y1 - y0)) / (
        (x1 - x0) ** 2 + (y1 - y0) ** 2
    )
    t = min(1.0, max(0.0, t))
    return math.dist((x0 + t * (x1 - x0), y0 + t * (y1 - y0)), point)


def test_end_view_texts_stay_inside_the_left_border() -> None:
    """The end view stands left of the section; its dowel callout and pin
    locations clear the sheet's left border."""
    dowel_x, _ = drawing.END_KEEP["PinPosDia"]
    rows = drawing.DIMENSION_CALLOUTS_BELOW["PinPosDia"].splitlines()
    assert dowel_x - max(map(len, rows)) * DIM_CHAR_WIDTH / 2.0 > BORDER + 0.002
    for name in ("PinPosY", "PinNegY"):
        x, _ = drawing.END_KEEP[name]
        assert x - len(".2756±.0009") * DIM_CHAR_WIDTH / 2.0 > BORDER + 0.002, name


def test_end_view_leaders_run_straight_in_without_crossing() -> None:
    """Farm run 20261009T224545531Z: each diameter leader runs from the near
    end of its text through the centre to the far rim, so the bore's crossed
    the upper pin hole and the (+Y) pin's crossed the bore."""
    cx, cy = drawing.END_CENTER
    bore_r = spec.BORE_DIA * drawing._S / 2000.0
    hole_r = spec.PIN_HOLE_DIA * drawing._S / 2000.0
    upper = (cx, cy + drawing.PIN_R)  # PinPosDia dimensions the +Y hole
    lower = (cx, cy - drawing.PIN_R)
    bore_x, bore_y = drawing.END_KEEP["BoreDia"]
    pin_x, pin_y = drawing.END_KEEP["PinPosDia"]
    for start in (bore_x - drawing._BORE_TEXT_HALF, bore_x):
        bore = _through_centre((start, bore_y), (cx, cy), bore_r)
        for hole in (upper, lower):
            assert _clearance(bore, hole) > hole_r
        for pin_start in (pin_x + drawing._PIN_TEXT_HALF, pin_x):
            pin = _through_centre((pin_start, pin_y), upper, hole_r)
            assert not _segments_cross(*bore, *pin)
            assert _clearance(pin, (cx, cy)) > bore_r
    # Neither text stands across section line A (x = centre) from its leader.
    assert bore_x - drawing._BORE_TEXT_HALF > cx + drawing.HALF_OD
    assert pin_x + drawing._PIN_TEXT_HALF < cx
    # Negative control: the run's pin leader left its text's near end at
    # about (108, 122) mm on the sheet and crossed the bore.
    run7_pin = _through_centre((0.108, 0.122), upper, hole_r)
    assert _clearance(run7_pin, (cx, cy)) < bore_r


def test_the_reamed_bore_is_the_marked_size_line_to_line_with_the_knurl() -> None:
    """Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35): the bore is
    the .2510 reamer's, pressed on MHA-PD-08's knurl, the collar's one torque
    path."""
    assert set(spec.DRAWING_DIMENSIONS) == {"BodyProfile", "BoreProfile", "PinHoleProfile"}
    assert spec.DRAWING_DIMENSIONS["BoreProfile"] == {"BoreDia"}
    assert "BoreDia" in drawing.END_KEEP
    assert spec.BORE_DIA == pytest.approx(0.2510 * 25.4) == shaft.KNURL_DIA
    # The analysis band the walls charge: what the reamer is taken to cut.
    assert spec.BORE_DIA_BAND == pytest.approx((0.0005 * 25.4, 0.0))
    assert max(shaft.KNURL_DIA_BAND) == pytest.approx(
        max(spec.BORE_DIA_BAND) + max(shaft.KNURL_INTERFERENCE)
    )
    for retired in (
        "BORE_DRILL", "BORE_CORE_CLEARANCE", "circle_overlap_area", "cone_cylinder_volume",
    ):
        assert not hasattr(spec, retired), retired


def _fresh_collar_spec():
    fresh_spec = importlib.util.spec_from_file_location("_collar_perturbed", spec.__file__)
    fresh = importlib.util.module_from_spec(fresh_spec)
    fresh_spec.loader.exec_module(fresh)
    return fresh


def test_the_knurl_band_must_be_this_bore_plus_its_press(monkeypatch) -> None:
    monkeypatch.setattr(shaft, "KNURL_DIA_BAND", (0.030, 0.0))
    with pytest.raises(AssertionError, match="knurl analysis band is not"):
        _fresh_collar_spec()


def test_the_stud_passes_the_reamed_bore(monkeypatch) -> None:
    assert max(shaft.THREAD_BLANK_LIMITS) < spec.BORE_DIA + min(spec.BORE_DIA_BAND)
    monkeypatch.setattr(shaft, "THREAD_BLANK_LIMITS", (6.30, 6.40))
    with pytest.raises(AssertionError, match="stud does not pass the reamed bore"):
        _fresh_collar_spec()


def test_the_knurled_press_holds_the_hand_torque_with_the_joint_margin(monkeypatch) -> None:
    """The brass sheared between the crests along the shortest knurl, half
    the cylinder and halved again for partial engagement, against the feed
    drag through 15:150 and a hand on the thumbnut (owner ruling 2026-11-29,
    #3902)."""
    capacity = (
        221.0 * 0.5 * 0.5 * math.pi * spec.BORE_DIA * shaft.KNURL_LENGTH_MIN
        * spec.BORE_DIA / 2.0
    )
    assert spec.KNURL_TORQUE_CAPACITY_NMM == pytest.approx(capacity)
    assert spec.KNURL_TORQUE_CAPACITY_NMM == pytest.approx(4032.0, abs=1.0)
    import pd_feed_drag

    assert spec.KNURL_TORQUE_DEMAND_NMM == pytest.approx(
        pd_feed_drag.FEED_TORQUE_AT_SLEEVE_NMM * 15 / 150
    )
    assert spec.HAND_TORQUE_ABUSE_NMM == 800.0
    assert spec.KNURL_TORQUE_CAPACITY_NMM >= spec.KNURL_TORQUE_MARGIN_MIN * max(
        spec.KNURL_TORQUE_DEMAND_NMM, spec.HAND_TORQUE_ABUSE_NMM
    )
    # Negative control: a knurl a fifth as long no longer holds the hand.
    monkeypatch.setattr(shaft, "KNURL_LENGTH_MIN", shaft.KNURL_LENGTH_MIN / 5.0)
    with pytest.raises(AssertionError, match="knurled press holds"):
        _fresh_collar_spec()


def test_fits_carry_named_bands_and_the_lengths_print_their_places() -> None:
    # The reamed bore and pin holes print their reamers' sizes with no band
    # (the knurl is turned to the bore, the dowels are the pin holes' gauges)
    # and the drive-pin offsets are REF targets, so only the O.D. carries a
    # native tolerance.
    assert model_toleranced_dimensions(part) == {
        ("BodyProfile", "CollarDia"): "*deviations(OD_BAND)",
    }
    # The seat O.D. and the drive-pin layout are the crank spigot's, so the
    # removable wheels fit either shaft.
    assert spec.OD == removable.SEAT_SPIGOT_DIA
    assert spec.PIN_CIRCLE_RADIUS == removable.PIN_CIRCLE_RADIUS
    assert spec.PIN_HOLE_DIA == removable.DRIVE_PIN_HOLE_DIA
    assert spec.DRAWING_PRECISION_BY_NAME["CollarLength"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["PinPosY"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["BoreDia"] == 4
    assert spec.DRAWING_PRECISION_BY_NAME["PilotDia"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["UndercutDia"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["UndercutCornerR"] == 3


def test_every_tight_band_names_its_registered_mate_at_its_callout() -> None:
    """drawing-guidelines.md rule 4: the mate's drawing number prints at the
    callout itself or in the numbered note it links to; a location dimension
    carries only its value and band (rule 7)."""
    mates = {
        "BoreDia": "pd-transgear-knob-shaft",
        "PinPosDia": "sh-vn-sprocket-drive-pin",
        "PilotDia": "pd-transgear-removable",
        "CollarDia": "pd-transgear-removable",
    }
    for name, stem in mates.items():
        callout = " ".join(drawing.DIMENSION_CALLOUTS_BELOW[name].split())
        assert _config.parts(stem)["number"] in callout, name
    assert spec.DOWEL_NUMBER == _config.parts("sh-vn-sprocket-drive-pin")["number"]
    # The reamed bore: its process, then the mate pressed in it, made to it
    # (rule 4 form 2; machinist review of run 20261130T103659311Z); no range
    # prints (the knurl, made last, carries the acceptance).
    bore_rows = drawing.DIMENSION_CALLOUTS_BELOW["BoreDia"].splitlines()
    assert bore_rows == [
        "REAM THRU",
        f"PRESS FIT; {spec.SHAFT_NUMBER} KNURL",
        "IS TURNED TO THIS BORE",
    ]
    assert f"{spec.SHAFT_NUMBER} KNURL IS TURNED TO THIS BORE" in " ".join(bore_rows)
    assert not re.search(r"\.\d", drawing.DIMENSION_CALLOUTS_BELOW["BoreDia"])
    # The reamed dowel holes: process and the linked gauge note, then the
    # mate and fit.  No reason line prints (owner ruling 2026-11-24): each
    # ream and tight band has its row in the necessity registry.
    dowel_rows = drawing.DIMENSION_CALLOUTS_BELOW["PinPosDia"].splitlines()
    assert dowel_rows == [
        f"2X REAM THRU, SEE NOTE {spec.REAM_NOTE}",
        f"PRESS FIT, DOWEL {spec.DOWEL_NUMBER}",
    ]
    registry = yaml.safe_load(
        (_config.CONFIG_DIR / "necessity" / "pd-transgear-drive-collar.yaml").read_text(
            encoding="utf-8"
        )
    )["necessity"]
    assert [row["id"] for row in registry] == ["N-01", "N-02", "N-03", "N-04", "N-05"]
    for row in registry:
        assert row["kind"] in {"trace", "mesh", "gap", "joint", "bought_seat"}
        assert len(row["reason"].split()) <= 10, row["id"]
    for needle in ("Ø.0930", "Ø.2510", "Ø.689", "Ø.378", "R.004 MAX"):
        assert sum(needle in row["feature"] for row in registry) == 1, needle
    bore_row = next(row for row in registry if "Ø.2510" in row["feature"])
    assert bore_row["kind"] == "joint"
    # Their acceptance is the pins themselves and the wheels' trial (notes).
    ream_note = spec.DRAWING_NOTES.splitlines()[spec.REAM_NOTE - 1]
    assert ream_note == "2. PRESS FIT: THE PIN IS THE GAUGE; NONE ENTERS ITS HOLE BY HAND."
    assert f"ALL 3 {spec.SPROCKET_NUMBER} WHEELS DROP ON FREELY" in spec.DRAWING_NOTES
    assert drawing.DIMENSION_SUFFIXES == {"UndercutCornerR": " MAX"}
    # Each REF offset links the flag note that gives its trial (rule 4).
    link = f"SEE NOTE {spec.TRIAL_NOTE}"
    assert drawing.DIMENSION_CALLOUTS_BELOW["PinPosY"] == link
    assert drawing.DIMENSION_CALLOUTS_BELOW["PinNegY"] == link
    assert spec.DRAWING_NOTES.splitlines()[spec.TRIAL_NOTE - 1].startswith(
        f"{spec.TRIAL_NOTE}. LOCATE BY TRIAL: "
    )
    # Rule 7: size and process lines plus at most two lines of words.
    assert all(
        len(text.splitlines()) <= 3 for text in drawing.DIMENSION_CALLOUTS_BELOW.values()
    )
    # The offsets print as REF targets.  PIN_OFFSET_TOL is the spacing
    # analysis the wheels' slip is charged (what the trial accepts), the
    # sprocket's own; the walls are charged PIN_CENTRE_SHIFT_MAX, the shop's
    # reamed-hole location row, which the trial does not bound (Codjiflo P1
    # on #3485).
    assert spec.PIN_OFFSET_TOL <= removable.DRIVE_PIN_OFFSET_TOL
    assert spec.PIN_OFFSET_TOL < printed_band_mm(3, unit=spec.UNIT)
    assert spec.PIN_CENTRE_SHIFT_MAX == pytest.approx(0.002 * 25.4)
    assert spec.PIN_OFFSET_TOL < spec.PIN_CENTRE_SHIFT_MAX
    import pd_transgear_removable_spec as wheel

    # The wheels' holes keep a printed band (the trial bounds only the
    # spacing, and their shift floats the chain toward MHA-DT-11's spigot):
    # +/-.0015 since owner ruling 2026-12-02, Q44 A.
    assert wheel.PIN_LOCATION_TOL == pytest.approx(0.0015 * 25.4)
    # No wall reads the spacing analysis: each moves by the whole shift.
    hole_r = (spec.PIN_HOLE_DIA + max(spec.PIN_HOLE_BAND)) / 2.0
    inner = spec.PIN_CIRCLE_RADIUS - spec.PIN_CENTRE_SHIFT_MAX - hole_r
    assert spec.PIN_HOLE_INNER_R_MIN == pytest.approx(inner)
    assert spec.BORE_PIN_WALL_WORST == pytest.approx(
        inner - (spec.BORE_DIA + max(spec.BORE_DIA_BAND)) / 2.0
    )
    rim = (spec.OD + min(spec.OD_BAND)) / 2.0 - (
        spec.PIN_CIRCLE_RADIUS + spec.PIN_CENTRE_SHIFT_MAX + hole_r
    )
    assert spec.DRIVE_PIN_COLLAR_RIM_WORST <= rim < spec.DRIVE_PIN_COLLAR_RIM_WORST + 0.0254


def test_drive_pin_rim_is_the_seat_shortfall() -> None:
    # 17.5 / 2 - 7.0 - 2.38 / 2 = 0.56, the seat interface's recorded rim.
    assert spec.DRIVE_PIN_COLLAR_RIM == pytest.approx(removable.SEAT_SPIGOT_RIM)
    # The O.D. keeps only the spigot's maximum; its minimum is held to -.004
    # to keep the rim (owner ruling 2026-11-01).
    assert spec.OD_BAND == pytest.approx((max(removable.SPIGOT_DIA_BAND), -0.1016))
    assert spec.DRIVE_PIN_COLLAR_RIM_WORST == pytest.approx(0.4572)  # .018
    assert spec.DRIVE_PIN_COLLAR_RIM_WORST > 0.0


def test_the_walls_over_the_bore_are_stated_at_or_over_the_floor() -> None:
    """Owner ruling 2026-11-29 (#3902) 1/4-20 stud: over the .2510 bore the
    pilot (Ø.398 at .XXX) and its undercut (Ø.378) hold walls under the .080
    target and at or over the .060 floor, stated on the sheet (rule 20)."""
    inch = 25.4
    assert spec.PILOT_WALL == pytest.approx((spec.PILOT_DIA - spec.BORE_DIA) / 2.0)
    assert spec.PILOT_WALL_WORST == pytest.approx(0.070 * inch)
    assert spec.UNDERCUT_WALL_WORST == pytest.approx(0.06075 * inch)
    assert spec.UNDERCUT_WALL_PRINTED == pytest.approx(0.060 * inch)
    for wall in (spec.PILOT_WALL_WORST, spec.UNDERCUT_WALL_WORST):
        assert spec.WALL_FLOOR - 1e-9 <= wall < spec.WALL_TARGET_MM
    wall_note = spec.DRAWING_NOTES.splitlines()[spec.WALL_NOTE - 1]
    assert wall_note == f"{spec.WALL_NOTE}. WALL OVER BORE: PILOT .070 MIN, UNDERCUT .060 MIN."
    for word in ("EXCEPTION", "ACCEPTED", "RULING", "RULE"):
        assert word not in wall_note
    # Negative control: the former Ø.39 (.XX) pilot's Ø.360 undercut leaves
    # its floor under .060 over this bore.
    bore_max = 0.2510 + 0.0005
    assert (0.360 - 0.005 - bore_max) / 2.0 < 0.060


def test_drive_pin_holes_clear_the_bore_and_the_pilot() -> None:
    # The unchanged dowel circle clears the bore and pilot.
    assert spec.BORE_PIN_WALL_WORST == pytest.approx(2.5677)  # .1011
    assert spec.BORE_PIN_WALL_WORST >= spec.WALL_TARGET_MM
    assert spec.PIN_HOLE_INNER_R_MIN == pytest.approx(5.76175)
    assert spec.PIN_HOLE_INNER_R_MIN > spec.PILOT_R_MAX
    # Negative controls: holes on a 6.0 radius break into the pilot; on a
    # 4.0 radius they leave the bore no wall.
    assert 6.0 - 0.051 - 1.19 < spec.PILOT_R_MAX
    assert 4.0 - 0.051 - 1.19 - (spec.BORE_DIA + max(spec.BORE_DIA_BAND)) / 2.0 < spec.WALL_FLOOR


def test_the_pilot_clears_the_wheel_bore() -> None:
    # Radial: (10.3124 - 10.2362) / 2 and (10.3124 + 0.1016 - 9.9822) / 2.
    # The pilot only clears the bore, at the title block's .XXX row (the .XX
    # row would break the wall over the bore): .398 ±.005, never an authored
    # band.
    assert spec.PILOT_DIA == pytest.approx(0.398 * 25.4)
    assert spec.PILOT_DIA_PLACES == 3
    assert spec.PILOT_DIA_BAND == pytest.approx((0.127, -0.127))
    assert spec.PILOT_BORE_CLEARANCE == pytest.approx((0.0381, 0.2159))
    # Negative control: a pilot at the wheel's bore size has no air.
    assert (removable.BORE_DIA - removable.BORE_DIA) / 2.0 <= 0.0


def test_the_pilot_is_faced_to_stand_proud_of_the_knob_wheel_from_the_blank() -> None:
    """R9-70: the fitted band is the shared plate band plus the proud range, the
    model's pilot lies inside it, and the blank faces to the longest fit with
    one finishing cut left."""
    plate_lo = removable.PLATE + min(removable.PLATE_BAND)
    plate_hi = removable.PLATE + max(removable.PLATE_BAND)
    assert spec.PILOT_LENGTH_FITTED_MIN == pytest.approx(
        plate_lo + min(spec.PILOT_PROUD_RANGE)
    )
    assert spec.PILOT_LENGTH_FITTED_MAX == pytest.approx(
        plate_hi + max(spec.PILOT_PROUD_RANGE)
    )
    assert (spec.PILOT_LENGTH_FITTED_MIN, spec.PILOT_LENGTH_FITTED_MAX) == (
        pytest.approx((2.7508, 2.9524))
    )
    assert (
        spec.PILOT_LENGTH_FITTED_MIN
        <= spec.PILOT_LENGTH
        <= spec.PILOT_LENGTH_FITTED_MAX
    )
    assert spec.PILOT_LENGTH == pytest.approx(2.9016)
    assert (
        spec.PILOT_BLANK_LENGTH_MIN
        >= spec.PILOT_LENGTH_FITTED_MAX + spec.FACING_ALLOWANCE - 1e-9
    )
    assert f"{_in(spec.PILOT_BLANK_LENGTH_MIN)} MIN" in drawing.FIT_NOTES
    fitted = steps.inch_window((spec.PILOT_LENGTH_FITTED_MIN, spec.PILOT_LENGTH_FITTED_MAX), 3)
    # [dwg.spec.notes]: the faced range prints on the length's own
    # dimension, never only in the note (#4689).
    callout = drawing.DIMENSION_CALLOUTS_BELOW["PilotLength"]
    assert f"FACED TO {fitted}" in callout
    assert callout.endswith(f"SEE NOTE {drawing.PILOT_NOTE}")
    assert fitted not in drawing.FIT_NOTES


def _in(value_mm: float) -> str:
    """A length in the sheet's three-place inches."""
    return f"{value_mm / 25.4:.3f}".removeprefix("0")


def _note(number: int) -> str:
    """Sheet note ``number`` as one line, its wrapped lines rejoined."""
    text = " ".join(drawing.FIT_NOTES.split())
    start = text.index(f"{number}. ")
    end = text.find(f" {number + 1}. ", start)
    return text[start : None if end < 0 else end]


def test_the_pilot_length_callout_points_at_its_facing_step() -> None:
    """Both matched facing operations are source-linked and renumber safely."""
    assert drawing.FIT_STEP_KEY == "pilot-faced-to-fit"
    assert steps.step_number(drawing.FIT_STEP_KEY) < steps.step_number(
        drawing.BODY_FIT_STEP_KEY
    )
    assert _note(drawing.PILOT_NOTE).endswith(
        f"PER {assembly_contract('pd-paper-drive').number} "
        f"STEP {steps.step_number(drawing.FIT_STEP_KEY)}."
    )
    # The part's own notes come first; the fit notes continue the list.
    part_notes = spec.DRAWING_NOTES.splitlines()
    assert part_notes[-1].startswith(f"{len(part_notes)}. ")
    assert (drawing.PILOT_NOTE, drawing.BODY_NOTE) == (
        len(part_notes) + 1, len(part_notes) + 2
    )


def test_the_thumbnut_bears_on_the_pilot_and_the_knob_wheel_floats() -> None:
    # The nut's rear countersink leaves a real annulus on the pilot.
    pilot_min = spec.PILOT_DIA + min(spec.PILOT_DIA_BAND)
    assert spec.NUT_PILOT_BEARING_WORST == pytest.approx((pilot_min - nut.CSK_DIA) / 2.0)
    assert spec.NUT_PILOT_BEARING_WORST > 0.0
    assert min(spec.KNOB_FLOAT_RANGE) > 0.0
    # Negative control: a pilot faced flush with the wheel leaves no float.
    assert spec.PILOT_LENGTH_FITTED_MIN - min(spec.PILOT_PROUD_RANGE) - 2.7 <= 0.0


def test_body_rear_face_reacts_at_f_over_the_whole_fitted_domain() -> None:
    assert spec.LENGTH == pytest.approx(3.2004)
    assert (spec.LENGTH_FITTED_MIN, spec.LENGTH_FITTED_MAX) == pytest.approx((2.794, 3.9116))
    assert spec.BODY_REAR_FACE_FROM_F == 0.0
    assert spec.BODY_BLANK_LENGTH_MIN >= spec.LENGTH_FITTED_MAX + spec.FACING_ALLOWANCE
    assert drawing.BODY_FIT_STEP_KEY == "collar-rear-faced-to-fit"
    callout = drawing.DIMENSION_CALLOUTS_BELOW["CollarLength"]
    fitted = steps.inch_window((spec.LENGTH_FITTED_MIN, spec.LENGTH_FITTED_MAX), 3)
    assert f"FITTED {fitted}" in callout
    assert callout.endswith(f"SEE NOTE {drawing.BODY_NOTE}")
    note = _note(drawing.BODY_NOTE)
    assert fitted not in note
    assert note.endswith(f"PER {steps.step_ref(drawing.BODY_FIT_STEP_KEY)}.")
    assert "SEATED ON MHA-PD-08 15T FRONT FACE" in note
    assert f"{_in(spec.BODY_BLANK_LENGTH_MIN)} MIN" in note
    assert spec.THUMBNUT_ENGAGEMENT_WORST >= shaft.ENGAGEMENT_FLOOR_D * shaft.THREAD_MAJOR
    assert spec.FRONT_BEARING_AREA_MIN > 0.0
    assert spec.NUT_KNURL_STEP_AIR > 0.0
    # The press is for good: the rear is faced before it (FIT_UP_NOTE).
    assert "BEFORE PRESSING" in spec.FIT_UP_NOTE.replace("\n", " ")


def test_notes_name_only_the_live_features() -> None:
    notes = f"{spec.DRAWING_NOTES}\n{drawing.FIT_NOTES}"
    assert f"{_in(spec.DRIVE_PIN_COLLAR_RIM_WORST)} MIN" in notes
    assert f"{_in(spec.PILOT_WALL_WORST)} MIN" in notes
    assert f"{_in(spec.BODY_BLANK_LENGTH_MIN)} MIN" in notes
    # drawing-guidelines.md rule 7 (notes: few, flagged, never a method):
    # the part's notes, then the drawing's numbered fit notes, each linked
    # from its feature by SEE NOTE n.
    assert [line[:3] for line in notes.splitlines() if not line.startswith(" ")] == [
        "1. ", "2. ", "3. ", "4. ", "5. ", "6. "
    ]
    assert "BROACH" not in notes and "EDM" not in notes
    assert drawing.NOTES_TEXT.startswith(
        f'$PRPSHEET:"Manufacturing Notes"\n{drawing.PILOT_NOTE}. '
    )
    for retired in ("SLOT", "SPRING PIN", "FLAT", "PERMANENT PIN", "BREAK"):
        assert retired not in notes, retired


def _notes_box(text: str, left: float, top: float) -> tuple[float, float, float]:
    """(right, bottom, top) of a top-left anchored default-format note."""
    lines = text.splitlines()
    return (
        left + max(map(len, lines)) * NOTE_CHAR_WIDTH,
        top - len(lines) * NOTE_LINE_PITCH,
        top,
    )


def test_the_notes_fit_left_of_the_title_block_and_under_the_views() -> None:
    template = DRAWING_TEMPLATES[drawing.SPEC.layout]
    left, top = drawing.NOTES_XY
    right, bottom, top = _notes_box(
        f"{spec.DRAWING_NOTES}\n{drawing.FIT_NOTES}", left, top
    )
    assert left > BORDER and right < template.title_block_left_m
    assert bottom > BORDER
    # The notes stay below both orthographic views' silhouettes.
    assert top < min(drawing.END_CENTER[1], drawing.SIDE_CENTER[1]) - drawing.HALF_OD
    # A deliberately oversized block is refused by the same border arithmetic.
    _, longer, _ = _notes_box("\n".join(["X"] * 100), left, top)
    assert longer < BORDER


def test_detail_b_and_the_undercut_dimensions_stand_clear() -> None:
    """Codjiflo r1 on #3838: the undercut's printing must not touch the
    isometric's note, the O.D.'s block, the pilot's block or the border."""
    gap = 0.00175  # the layout audit's text gap
    template = DRAWING_TEMPLATES[drawing.SPEC.layout]
    right_border = template.width_m - BORDER
    top_border = template.height_m - BORDER
    cx, cy = drawing.DETAIL_CENTER
    crop = drawing.DETAIL_CROP_RADIUS
    label_half = len("SCALE 10 : 1") * NOTE_CHAR_WIDTH / 2.0
    label_bottom = drawing.DETAIL_LABEL_XY[1] - 2.0 * NOTE_LINE_PITCH
    # The O.D.'s three-row block under the detail: its top row 4 mm over its
    # keep, its widest row centred on the dimension line.
    od_x, od_y = drawing.SIDE_KEEP["CollarDia"]
    od_half = len("CLEARS CHAIN MHA-SH-VN-50") * DIM_CHAR_WIDTH / 2.0
    od_top = od_y + 0.010
    assert label_bottom > od_top + gap or cx - label_half > od_x + od_half + gap
    # The isometric's note, upper-left anchored, lies far below the detail.
    iso_left, iso_top = drawing.ISO_NOTE_XY
    assert label_bottom - NOTE_LINE_PITCH > iso_top + gap
    # Every detail text stays inside the border and above the label's row.
    corner_x, corner_y = drawing.DETAIL_KEEP["UndercutCornerR"]
    corner_half = len("R.004 MAX") * NOTE_CHAR_WIDTH / 2.0
    assert corner_x + corner_half < right_border - gap
    # Wholly outside the detail's circle (Codjiflo r2 on #3838).
    assert corner_x - corner_half > cx + crop + gap
    width_x, width_y = drawing.DETAIL_KEEP["UndercutWidth"]
    assert width_x == pytest.approx(cx)
    assert cy + crop < top_border - gap
    assert width_y + NOTE_LINE_PITCH < top_border - gap
    assert width_y > drawing._PILOT_TOP_IN_DETAIL + NOTE_LINE_PITCH
    # The undercut's Ø and its note link read over the pilot's upper
    # witness, right of the overall's pilot witness and left of the O.D.'s
    # block; its dimension line runs up past the pilot's block, whose rows
    # start right of it.
    under_x, under_y = drawing.SIDE_KEEP["UndercutDia"]
    pilot_x, pilot_y = drawing.SIDE_KEEP["PilotDia"]
    under_half = len("SEE NOTE 4") * DIM_CHAR_WIDTH / 2.0
    pilot_half = max(map(len, drawing.DIMENSION_CALLOUTS_BELOW["PilotDia"].splitlines())) * DIM_CHAR_WIDTH / 2.0
    assert under_x - under_half > drawing._PILOT_X + gap
    pilot_top = drawing.SIDE_CENTER[1] + drawing.HALF_PILOT
    under_bottom = under_y - 1.5 * NOTE_LINE_PITCH
    assert under_bottom > pilot_top + gap
    assert under_x + under_half + gap < od_x - od_half
    assert under_x + gap < pilot_x - pilot_half
    assert pilot_x + pilot_half + gap < od_x
    assert pilot_y == drawing.SIDE_CENTER[1]


def test_both_three_place_diameters_link_the_wall_note() -> None:
    """Machinist review of run 20261130T103659311Z: note 4's walls over the
    bore are linked from the Ø.398 and the Ø.378 that hold them (rules 3, 7);
    each callout keeps at most two lines of words."""
    link = f"SEE NOTE {spec.WALL_NOTE}"
    for name in ("PilotDia", "UndercutDia"):
        rows = drawing.DIMENSION_CALLOUTS_BELOW[name].splitlines()
        assert rows[-1] == link, name
        assert len(rows) <= 2, name
    assert spec.DRAWING_NOTES.splitlines()[spec.WALL_NOTE - 1].startswith(
        f"{spec.WALL_NOTE}. WALL OVER BORE: "
    )


def test_volume_gate_removes_the_undercut_bore_and_pin_holes() -> None:
    bore_r = spec.BORE_DIA / 2.0
    assert part.V_BORE == pytest.approx(math.pi * bore_r**2 * (spec.LENGTH + spec.PILOT_LENGTH))
    assert part.V_PIN_HOLES == pytest.approx(
        2.0 * math.pi * (spec.PIN_HOLE_DIA / 2.0) ** 2 * spec.LENGTH
    )
    # The pilot-root undercut's ring, less its seat corner's round (owner
    # ruling (Pedro), 2026-11-29, option A).
    undercut_r, corner = spec.UNDERCUT_DIA / 2.0, spec.UNDERCUT_CORNER_R_MAX
    ring = math.pi * ((spec.PILOT_DIA / 2.0) ** 2 - undercut_r**2) * spec.UNDERCUT_WIDTH
    assert 0.95 * ring < part.V_UNDERCUT < ring
    assert ring - part.V_UNDERCUT == pytest.approx(
        (1.0 - math.pi / 4.0) * corner**2 * 2.0 * math.pi * (undercut_r + corner / 3.0),
        rel=0.05,
    )
    assert part.V_TOTAL == pytest.approx(
        part.V_COLLAR + part.V_PILOT - part.V_UNDERCUT - part.V_BORE - part.V_PIN_HOLES
    )


def test_registry_row_is_the_turned_brass_mha_152() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == "MHA-PD-22"
    assert int(row["quantity"]) == 1
    assert "C36000" in row["material_specification"]
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"


class _ReferenceDisplay:
    """Native SetText is void; success is visible only through GetText."""

    def __init__(self, *, persists: bool = True) -> None:
        self.text = {1: "", 2: ""}
        self.persists = persists

    def SetText(self, which: int, value: str) -> None:
        if self.persists:
            self.text[which] = value

    def GetText(self, which: int) -> str:
        return self.text[which]


def test_body_reference_refuses_method_shaped_text_readback(monkeypatch) -> None:
    display = _ReferenceDisplay()
    display.GetText = lambda _which: display.SetText
    dimension = SimpleNamespace(
        SystemValue=spec.LENGTH / 1000.0,
        Tolerance=SimpleNamespace(Type=0),
    )
    monkeypatch.setattr(part, "_named_dimension", lambda *_args: (display, dimension))
    with pytest.raises(RuntimeError, match="reference"):
        part._fitted_length_reference(object(), "CollarLength", spec.LENGTH)


def test_the_rear_mouth_clears_the_neck_and_the_knurl_stays_in_the_body(monkeypatch) -> None:
    inch = 25.4
    # The rear mouth, at the title block's break, stands clear of the neck's
    # largest root corner (the knurl's runout spent); the press leaves no float.
    reach = (
        shaft.FRONT_RELIEF_DIA_MAX / 2.0 + shaft.FRONT_CORNER_RADIUS_MAX
        + shaft.KNURL_TOTAL_RUNOUT / 2.0
    )
    assert spec.ROOT_CORNER_BORE_AIR_MIN == pytest.approx(spec.BORE_DIA / 2.0 - reach)
    assert spec.ROOT_CORNER_BORE_AIR_MIN == pytest.approx(0.3941, abs=1e-6)  # .0155
    # The rear face's bearing annulus on the gear starts outside the mouth,
    # its break, the knurl's runout and the gear's runout.
    assert spec.FRONT_BEARING_INNER_RADIUS_MAX > spec.BORE_DIA / 2.0 + spec.BORE_EDGE_BREAK_MAX
    assert spec.FRONT_BEARING_AREA_MIN == pytest.approx(10.72, abs=0.01)
    # The knurl ends inside the shortest fitted body, behind the front
    # mouth's break: the press never loads the pilot's thin wall.
    assert spec.KNURL_BODY_INSET_MIN >= -1e-9
    monkeypatch.setattr(shaft, "KNURL_FRONT_FROM_F", shaft.KNURL_FRONT_FROM_F + 0.5)
    with pytest.raises(AssertionError, match="knurl's press reaches the pilot's thin wall"):
        _fresh_collar_spec()


def _plane(normal: tuple[float, float, float], offset_mm: float):
    from _gtol_face import FaceGeometry

    point = tuple(value * offset_mm / 1000 for value in normal)
    return FaceGeometry(None, 4001, (*normal, *point), normal, ())


def _cylinder(dia_mm: float, y_mm: float, z0_mm: float, z1_mm: float):
    from _gtol_face import FaceGeometry

    r = dia_mm / 2
    box = tuple(v / 1000 for v in (-r, y_mm - r, z0_mm, r, y_mm + r, z1_mm))
    params = (0.0, y_mm / 1000, 0.0, 0.0, 0.0, 1.0, r / 1000)
    return FaceGeometry(None, 4002, params, None, box)


def test_the_collar_declares_one_owner_per_face() -> None:
    import export_features
    from _gtol_face import FaceGeometry

    manifest = export_features.requirement_manifest("pd_transgear_drive_collar")
    assert list(manifest["features"]) == [
        "seat_face",
        "pilot_face",
        "rear_face",
        "outer",
        "pilot",
        "pilot_undercut",
        "bore",
        "dowel_a",
        "dowel_b",
    ]
    length, pilot = spec.LENGTH, spec.PILOT_LENGTH
    r = spec.PIN_CIRCLE_RADIUS
    faces = {
        "seat_face": _plane((0.0, 0.0, -1.0), 0.0),
        "pilot_face": _plane((0.0, 0.0, -1.0), pilot),
        "rear_face": _plane((0.0, 0.0, 1.0), length),
        "outer": _cylinder(spec.OD, 0.0, 0.0, length),
        "pilot": _cylinder(spec.PILOT_DIA, 0.0, -pilot, 0.0),
        "pilot_undercut": _cylinder(spec.UNDERCUT_DIA, 0.0, -spec.UNDERCUT_WIDTH, 0.0),
        "bore": _cylinder(spec.BORE_DIA, 0.0, -pilot, length),
        "dowel_a": _cylinder(spec.PIN_HOLE_DIA, r, 0.0, length),
        "dowel_b": _cylinder(spec.PIN_HOLE_DIA, -r, 0.0, length),
    }
    selectors = export_features.feature_selectors("pd_transgear_drive_collar")
    for name, face in faces.items():
        owners = [
            owner
            for owner, specs in selectors.items()
            if any(selector.matches(face) for selector in specs)
        ]
        assert owners == [name], name
    # The undercut's seat corner: a torus round the axis, its tube the
    # corner's R.004 MAX, centred that far out from the floor.
    corner = FaceGeometry(
        None,
        4005,
        (
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            1.0,
            (spec.UNDERCUT_DIA / 2.0 + spec.UNDERCUT_CORNER_R_MAX) / 1000,
            spec.UNDERCUT_CORNER_R_MAX / 1000,
        ),
        None,
        (),
    )
    owners = [
        owner
        for owner, specs in selectors.items()
        if any(selector.matches(corner) for selector in specs)
    ]
    assert owners == ["pilot_undercut"]


def test_collar_feature_bands_are_the_printed_ones() -> None:
    import export_features

    def _in(value: float) -> float:
        return value * 25.4

    manifest = export_features.requirement_manifest("pd_transgear_drive_collar")
    features = manifest["features"]
    assert features["outer"]["dia"] == pytest.approx([_in(0.685), _in(0.689)], abs=1e-3)
    assert features["pilot"]["dia"] == pytest.approx([_in(0.393), _in(0.403)])
    # Detail B's undercut (owner ruling (Pedro), 2026-11-29, option A; owner
    # ruling 2026-11-29 (#3902) 1/4-20 stud).
    undercut = features["pilot_undercut"]
    assert undercut["dia"] == pytest.approx([_in(0.373), _in(0.383)])
    assert undercut["width"] == pytest.approx([_in(0.05), _in(0.07)])
    assert undercut["corner_radius_max"] == pytest.approx(_in(0.004))
    assert undercut["mate"] == "MHA-PD-09"
    # The reamed bore: the reamer's size, its analysis band (no printed
    # band), pressed on MHA-PD-08's knurl.
    bore = features["bore"]
    assert bore["dia"] == pytest.approx([_in(0.2510), _in(0.2515)])
    assert bore["thru"] is True and bore["process"] == "ream"
    assert bore["mate"] == "MHA-PD-08"
    for name, sign in (("dowel_a", 1.0), ("dowel_b", -1.0)):
        dowel = features[name]
        # ANALYSIS bands, bound only because the adapter requires limits: the
        # sheet prints neither (the dowel is the gauge, the offset a REF
        # target tried with the wheels).  The offset's is the shop's
        # reamed-hole location row, what the walls are charged.
        assert dowel["dia"] == pytest.approx([_in(0.0930), _in(0.0935)])
        offset = [_in(0.2756 - 0.002), _in(0.2756 + 0.002)]
        assert dowel["offset"] == pytest.approx(offset, abs=2e-3)
        assert dowel["at"] == pytest.approx([0.0, sign * spec.PIN_CIRCLE_RADIUS, 0.0])
        assert dowel["thru"] is True and dowel["process"] == "ream"
        assert dowel["mate"] == "MHA-SH-VN-60"
    # Supplied long, faced to fit at assembly (notes 5 and 6).
    pilot, rear = features["pilot_face"], features["rear_face"]
    assert pilot["supply_length_min"] == pytest.approx(_in(0.134))
    assert rear["supply_length_min"] == pytest.approx(_in(0.175))
    assert rear["fitted_length"] == pytest.approx([_in(0.110), _in(0.154)])
    assert pilot["note"].startswith(f"{drawing.PILOT_NOTE}. PILOT: SUPPLY .134 MIN")
    assert rear["note"].startswith(f"{drawing.BODY_NOTE}. BODY: SUPPLY .175 MIN")
    assert pilot["faced_at"] == rear["faced_at"] == "assembly"
    for retired in ("flat_pin_hole", "flat_pin_floor", "rear_break"):
        assert retired not in features

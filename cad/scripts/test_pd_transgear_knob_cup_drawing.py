"""Offline contracts for the transgear knob cup (MHA-PD-16) drawing."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import pytest

import _config
import build_pd_transgear_knob_cup as part
import draw_pd_transgear_knob_cup as drawing
import pd_transgear_knob_bush_geometry as bush
import pd_transgear_knob_cup_spec as spec
import pd_transgear_knob_shaft_spec as knob_shaft
import pd_vn_transgear_knob_cup_screw_spec as screw
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _hole_spec import TAP_DRILL_MM
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import drilled_oversize_mm, printed_band_mm

IN = 25.4


def _band(places: int) -> float:
    """The +/- the title block prints for ``places`` (what the shop reads)."""
    return printed_band_mm(places, unit=spec.UNIT)


def _fresh_spec():
    fresh_spec = importlib.util.spec_from_file_location("_cup_perturbed", spec.__file__)
    fresh = importlib.util.module_from_spec(fresh_spec)
    fresh_spec.loader.exec_module(fresh)
    return fresh


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-knob-cup.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-knob-cup.pdf")
    assert (
        DRAWINGS_BY_NAME["pd_transgear_knob_cup"].script
        == Path(drawing.__file__).resolve()
    )
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_prints_once_with_model_places() -> None:
    """Rule 11: the turner reads every turned size and both floor corners on
    A-A; the web's drill prints on the face view, where it shows round."""
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    # The floor corners are sketch arcs in the profile: a fillet feature's
    # radius did not import into the section (farm r3).
    assert set(spec.DRAWING_DIMENSIONS["CupProfile"]) == {
        "CupDia",
        "CupLength",
        "BoreDia",
        "PilotDepth",
        "CboreDia",
        "CboreDepth",
        "PilotFloorR",
        "PocketFloorR",
    }
    assert set(spec.DRAWING_DIMENSIONS) == {"CupProfile", "WebHole"}
    assert set(drawing.SECTION_KEEP) == set(spec.DRAWING_DIMENSIONS["CupProfile"])
    assert (
        set(drawing.FACE_KEEP) == set(spec.DRAWING_DIMENSIONS["WebHole"]) == {"HoleDia"}
    )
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
    assert set(drawing.SECTION_CALLOUTS) <= set(drawing.SECTION_KEEP)
    assert set(drawing.FACE_CALLOUTS) <= set(drawing.FACE_KEEP)


def test_the_section_cuts_the_cup_axis_and_lies_level_beside_the_face_view() -> None:
    (x0, y0), (x1, y1) = drawing.SECTION_LINE
    assert x0 == x1 == drawing.FACE_CENTER[0]
    assert y0 < drawing.FACE_CENTER[1] - drawing.HALF_OD
    assert y1 > drawing.FACE_CENTER[1] + drawing.HALF_OD
    # A quarter turn makes the vertical cut the Front plane (the profile's).
    assert abs(math.remainder(drawing.FACE_VIEW_ANGLE, math.pi)) == pytest.approx(
        math.pi / 2.0
    )
    assert drawing.SECTION_CENTER[1] == drawing.FACE_CENTER[1]
    assert drawing.SECTION_CENTER[0] > drawing.FACE_CENTER[0]
    assert drawing.FRONT_FACE_X == pytest.approx(
        drawing.SECTION_CENTER[0] + spec.LENGTH * drawing._S / 2000.0
    )


def _block_half_width(text: str, anchor: tuple[float, float]) -> float:
    """The larger of the generic estimate and the 2.45 mm a character
    draw_mg_magnifying_wheel measured on a farm render."""
    from _layout_geometry import estimate_text_box

    halves = []
    for line in text.splitlines():
        box = estimate_text_box(line, anchor=anchor, height=0.0035, reference=5)
        assert box is not None
        halves.append(max(box.xmax - anchor[0], len(line) * 0.00245 / 2.0))
    return max(halves)


def test_pilot_callout_names_its_bonded_mate_and_stands_clear_below_the_pilot() -> None:
    """Rule 4, form 2, and rule 23: the pilot is made to fit its mate; its
    size prints REF, the callout says what it is bored to and links the note
    that names the fit, its clearance and what that keeps."""
    shaft = _config.parts("pd-transgear-knob-shaft")["number"]
    callout = " ".join(drawing.BORE_CALLOUT.split())
    # Rule 7, machinist review r10: no tool or method words; the section
    # draws the flat floor and R.005 MAX limits its corner.
    assert "END MILL" not in callout and "FLAT BOTTOM" not in callout
    assert callout == f"BORE TO {shaft} SEE NOTE {drawing.FIT_NOTE}"
    assert spec.REFERENCE_DIMENSIONS == frozenset({"BoreDia"})
    # Owner ruling 2026-11-24: the reason is the registry's, not the sheet's.
    assert drawing.FIT_NOTE_TEXT == (
        f"{drawing.FIT_NOTE}. BONDED FIT ON {shaft}: CLEARANCE "
        f"{spec.BORE_CLEARANCE_TEXT}."
    )
    assert drawing.FIT_NOTE_TEXT in drawing.NOTES
    assert spec.BORE_CLEARANCE_TEXT == ".0005-.005"
    assert spec.PILOT_CLEARANCE == pytest.approx((0.0005 * IN, 0.005 * IN))
    # Every printed row stands a space off the dimension line, and a closing
    # no-break-space row keeps the shelf off the parentheses' tails.
    printed = drawing.SECTION_CALLOUTS["BoreDia"]
    rows = printed.splitlines()
    assert rows[:-1] == [f" {row}" for row in drawing.BORE_CALLOUT.splitlines()]
    assert rows[-1] == "\u00a0"
    # Rule 7: two lines of words, 24 characters each.
    assert all(len(row) <= 24 for row in drawing.BORE_CALLOUT.splitlines())

    anchor = drawing.SECTION_KEEP["BoreDia"]
    half = _block_half_width(printed, anchor)
    # Right of the front face, left of the isometric (about the O.D. wide).
    assert anchor[0] - half > drawing.FRONT_FACE_X + 0.010
    assert anchor[0] + half < drawing.ISO_CENTER[0] - drawing.HALF_OD - 0.010
    # Wholly below the pilot's lower extension line, above the title block.
    top = anchor[1] + drawing.BORE_BLOCK_HALF_HEIGHT
    assert top + 0.003 < drawing.SECTION_CENTER[1] - drawing.HALF_BORE
    assert anchor[1] - drawing.BORE_BLOCK_HALF_HEIGHT > 0.075
    # Right of the section caption ("SECTION A-A", 45 mm wide on eecbf88).
    assert anchor[0] - half > drawing.CAPTION_XY[0] + 0.0225 + 0.005


def test_supply_sizes_cite_note_1_and_the_depth_prints_its_fitted_range() -> None:
    """Rule 19: a size set at assembly prints its supply size and its fitted
    range, the range on the size's own dimension ([dwg.spec.notes], #4689),
    the note the step that sets it."""
    import pd_paper_drive_assembly_steps as steps

    for name in ("CupLength", "PilotDepth"):
        assert drawing.SECTION_CALLOUTS[name] == "SEE NOTE 1"
    assert drawing.SECTION_CALLOUTS_ABOVE == {
        "PilotDepth": f"FITTED {spec.PILOT_DEPTH_FITTED_TEXT}"
    }
    note = " ".join(drawing.NOTES.split())
    assert note.startswith("NOTES: 1. LENGTH AND PILOT DEPTH ARE SUPPLY SIZES.")
    assert f"FITTED AT {steps.step_ref('knob-stack-fitted')}. {drawing.FIT_NOTE}. " in note
    assert spec.PILOT_DEPTH_FITTED_TEXT not in note
    # Rule 7: four note lines at most.
    assert len(drawing.NOTES.splitlines()) - 1 <= 4
    assert spec.PILOT_DEPTH_FITTED_TEXT == ".113-.151"
    # The float and the facing action are the assembly step's, not the part's.
    assert "END FLOAT" not in note and "FACE THE" not in note
    # Below the face view, left of the section.
    assert drawing.NOTES_XY[1] < drawing.FACE_CENTER[1] - drawing.HALF_OD - 0.010


def test_web_hole_prints_its_drill_on_the_face_view() -> None:
    assert drawing.FACE_CALLOUTS == {"HoleDia": "#33 DRILL THRU"}
    x, y = drawing.FACE_KEEP["HoleDia"]
    assert y > drawing.FACE_CENTER[1] + drawing.HALF_OD
    assert x < drawing.FACE_CENTER[0]


def test_depth_rows_stand_above_the_section_clear_of_each_other() -> None:
    top = drawing.SECTION_TOP
    rear, front = drawing.REAR_FACE_X, drawing.FRONT_FACE_X
    cbore_x, cbore_y = drawing.SECTION_KEEP["CboreDepth"]
    pilot_x, pilot_y = drawing.SECTION_KEEP["PilotDepth"]
    length_x, length_y = drawing.SECTION_KEEP["CupLength"]
    assert cbore_y == pilot_y > top + 0.005
    # r6 audit: ".108" (8.5 mm) inside its 11 mm span stood 1.39 mm from the
    # length's extension line (2.0 wanted); it stands outside left of the
    # rear face, 2 mm or more clear of that shared line.  r11: its third
    # place states its function on the row under it, which runs over the
    # O.D.'s upper extension line and ends right of the cutting line's letter.
    import pd_transgear_knob_cup_notes as notes

    assert drawing.CBORE_DEPTH_CALLOUT is notes.CBORE_DEPTH_CALLOUT == "HOLDS WEB .080 MIN"
    assert drawing.SECTION_CALLOUTS["CboreDepth"] == drawing.CBORE_DEPTH_CALLOUT
    assert spec.WEB_MIN == pytest.approx(0.080 * IN, abs=1e-9)
    cbore_half = drawing.CBORE_DEPTH_TEXT_HALF_WIDTH
    assert cbore_x + cbore_half < rear - 0.002
    assert drawing.CBORE_DEPTH_ON_SHEET < 2.0 * (cbore_half + 0.002)
    row_bottom = cbore_y - 0.005 - 0.00175
    assert row_bottom > top + 0.002
    letter_right = drawing.FACE_CENTER[0] + 0.023  # "A" beside the arrow, r11
    assert cbore_x - cbore_half > letter_right + 0.005
    # r5 render: ".152 / SEE NOTE 1" (24 mm) over its 15 mm span was struck
    # by the length's extension line from the front face and by the pocket
    # depth's arrow.  Its text now stands wholly right of the front face.
    half = drawing.DEPTH_TEXT_HALF_WIDTH
    assert drawing.SECTION_CALLOUTS["PilotDepth"] == "SEE NOTE 1"
    assert pilot_x - half > front + 0.002
    # Its fitted range, the widest row, above the value, too (#4689).
    assert pilot_x - drawing.FITTED_DEPTH_TEXT_HALF_WIDTH >= front + 0.002 - 1e-9
    assert drawing.PILOT_DEPTH_ON_SHEET < 2.0 * half  # why it cannot sit inside
    # The length a row higher, its NOTE 1 reference clear of the depths.
    assert length_y - pilot_y > 0.012
    assert length_x == drawing.SECTION_CENTER[0]


def test_front_finish_caption_names_the_bush_rear_face() -> None:
    bush_number = _config.parts("pd-transgear-knob-bush")["number"]
    assert bush_number == drawing.BUSH_NUMBER == "MHA-PD-28"
    caption = " ".join(drawing.FRONT_FINISH_CAPTION.split())
    assert "THRUST FACE" in caption
    assert caption == f"THRUST FACE ON {bush_number}"
    assert len(drawing.FRONT_FINISH_CAPTION.splitlines()) == 2
    # Machinist review r10: over the symbol the caption stood on the pilot
    # depth's row and read as that dimension's words.  It hangs on the
    # symbol's row, right of the Ra text, short of the isometric's outline
    # and over the pilot Ø's upper arrow.
    left, top = drawing.FRONT_FINISH_CAPTION_XY
    width, height = drawing.FRONT_FINISH_CAPTION_SIZE_M
    symbol = drawing.FRONT_FINISH[1]
    assert left > symbol[0] + 0.0137 + 0.002
    assert top - height < symbol[1] + 0.0043 < symbol[1] + 0.0068 < top
    assert left + width < drawing.ISO_CENTER[0] - 0.0372 - 0.0015
    upper_extension = drawing.SECTION_CENTER[1] + drawing.HALF_BORE
    assert top - height > upper_extension + 0.0035 + 0.002
    pilot_text_right = (
        drawing.SECTION_KEEP["PilotDepth"][0] + drawing.DEPTH_TEXT_HALF_WIDTH
    )
    assert left > pilot_text_right + 0.020
    # The pick is on the front face's cut edge, above the pilot's upper
    # extension line; the symbol stands level with it, so the leader runs
    # straight in under the pilot depth's text.
    (pick_x, pick_y), (symbol_x, symbol_y) = drawing.FRONT_FINISH
    assert pick_x == drawing.FRONT_FACE_X
    rise = pick_y - drawing.SECTION_CENTER[1]
    assert drawing.HALF_BORE + 0.003 < rise < drawing.HALF_OD - 0.003
    assert symbol_y == pick_y
    # The leader and symbol stay under the pilot depth's row (its text
    # bottom ~2.8 mm under its keep), the caption right of that text.
    pilot_right = drawing.SECTION_KEEP["PilotDepth"][0] + drawing.DEPTH_TEXT_HALF_WIDTH
    assert symbol_x - 0.0015 > pilot_right + 0.003
    assert drawing.FRONT_FINISH_CAPTION_XY[0] > pilot_right + 0.002
    # The Ra text (~14 mm right of the V) ends short of the bore Ø's line.
    assert symbol_x + 0.014 < drawing.SECTION_KEEP["BoreDia"][0] - 0.005


def test_cup_diameters_stand_between_the_face_view_and_the_section() -> None:
    from _layout_geometry import estimate_text_box

    od_anchor = drawing.SECTION_KEEP["CupDia"]
    od_box = estimate_text_box("Ø.44", anchor=od_anchor, height=0.0035, reference=2)
    cbore_anchor = drawing.SECTION_KEEP["CboreDia"]
    cbore_box = estimate_text_box(
        "Ø.25", anchor=cbore_anchor, height=0.0035, reference=2
    )
    assert od_box is not None and cbore_box is not None
    # Clear of the face view's centre-mark tail and of the section.
    assert od_box.xmin > drawing.FACE_CENTER[0] + drawing.HALF_OD + 0.010
    assert cbore_box.xmax < drawing.REAR_FACE_X - 0.003
    assert od_anchor[1] == drawing.SECTION_CENTER[1]
    # The pocket's text stands below the O.D.'s, clear of it.
    assert cbore_box.ymax < od_box.ymin or cbore_box.xmin > od_box.xmax
    assert cbore_anchor[1] < drawing.SECTION_CENTER[1] - drawing.HALF_CBORE
    assert cbore_anchor[1] > drawing.SECTION_CENTER[1] - drawing.HALF_OD
    # The native caption hangs below the section and its corner-radius row.
    assert drawing.CAPTION_XY[1] < drawing.SECTION_CENTER[1] - drawing.HALF_OD - 0.005


def test_floor_corners_print_their_max_radius_and_the_mate_each_seats() -> None:
    """Rule 16: each corner's largest acceptable radius, and under it the
    mate that seats past the corner, by its number (rule 4; machinist review
    2026-11-23: an R MAX under the title block's named no mate).  One row
    under the section, above the caption: the pocket's block runs left from
    its corner, the pilot's right from its own, apart, left of the pilot
    Ø's dimension line."""
    callouts = drawing.SECTION_CALLOUTS
    assert callouts["PilotFloorR"] == "SEATS MHA-PD-08 END"
    assert callouts["PocketFloorR"] == "SEATS MHA-PD-VN-71 HEAD"
    pocket = drawing.SECTION_KEEP["PocketFloorR"]
    pilot = drawing.SECTION_KEEP["PilotFloorR"]
    assert pocket[1] == pilot[1] < drawing.SECTION_BOTTOM - 0.005
    assert drawing.CAPTION_XY[1] < pocket[1] - 0.010
    # The widths the sheet is laid out with, never under the estimate's.
    pocket_half = drawing.POCKET_CORNER_HALF_WIDTH
    pilot_half = drawing.PILOT_CORNER_HALF_WIDTH
    assert pocket_half >= _block_half_width(callouts["PocketFloorR"], pocket)
    assert pilot_half >= _block_half_width(callouts["PilotFloorR"], pilot)
    # Each block's near end under its own corner.
    pocket_corner = drawing.REAR_FACE_X + spec.CBORE_DEPTH * drawing._S / 1000.0
    pilot_corner = drawing.FRONT_FACE_X - spec.PILOT_DEPTH * drawing._S / 1000.0
    assert pocket[0] + pocket_half == pytest.approx(pocket_corner, abs=0.004)
    assert pilot[0] - pilot_half == pytest.approx(pilot_corner, abs=0.004)
    assert pilot[0] - pilot_half - (pocket[0] + pocket_half) >= 0.008
    # The pocket's block right of the cutting line's lower letter, the
    # pilot's left of the pilot Ø's dimension line.
    assert pocket[0] - pocket_half > drawing.FACE_CENTER[0] + drawing.HALF_OD
    bore = drawing.SECTION_KEEP["BoreDia"]
    assert pilot[0] + pilot_half + 0.010 < bore[0]


def test_floor_corners_are_max_limits_that_clear_their_mates() -> None:
    """The journal's least .010 rear chamfer clears the pilot's R.005 MAX
    floor corner, and the head lands inside the pocket's R.010 MAX one."""
    assert spec.PILOT_FLOOR_R_MAX == pytest.approx(0.005 * IN)
    assert spec.POCKET_FLOOR_R_MAX == pytest.approx(0.010 * IN)
    assert spec.CORNER_SUFFIX == " MAX"
    assert spec.CORNER_TOL_TYPE == 0
    assert knob_shaft.REAR_CHAMFER_MIN == pytest.approx(0.010 * IN)
    assert knob_shaft.REAR_CHAMFER_MIN >= spec.PILOT_FLOOR_R_MAX
    cbore_min = spec.CBORE_DIA - _band(spec.CBORE_DIA_PLACES)
    clearance = cbore_min / 2.0 - spec.POCKET_FLOOR_R_MAX - screw.HEAD_DIA / 2.0
    assert spec.HEAD_CORNER_CLEARANCE_MIN == pytest.approx(clearance)
    assert clearance == pytest.approx(0.040 * IN, abs=1e-9)


def test_a_sharper_journal_chamfer_refuses_the_pilot_corner(monkeypatch) -> None:
    monkeypatch.setattr(knob_shaft, "REAR_CHAMFER_MIN", 0.1)
    with pytest.raises(AssertionError, match="pilot floor corner"):
        _fresh_spec()


def test_no_dimension_carries_a_model_band() -> None:
    assert model_toleranced_dimensions(part) == {}
    # A bonded seat made to fit the journal: REF, its analysis band what the
    # 1/4 end mill is taken to cut, +.003/0 (fit audit 2026-11-23).
    assert spec.BORE_DIA == pytest.approx(0.250 * IN)
    assert spec.BORE_BAND == pytest.approx((0.003 * IN, 0.0))


def test_owner_sizes_follow_the_bush_stub() -> None:
    """Owner ruling 2026-11-20 (Pedro), #2425: "pd-16 diameter should also be
    reduced to match new knob bush"; #3741 widens the rear pocket to .25."""
    assert spec.OD == pytest.approx(0.44 * IN)
    assert round(bush.PRESS_DIA / IN, spec.OD_PLACES) == pytest.approx(spec.OD / IN)
    assert spec.LENGTH == pytest.approx(0.37 * IN)
    assert spec.PILOT_DEPTH == pytest.approx(0.162 * IN)
    assert spec.CLEAR_HOLE_DIA == pytest.approx(0.113 * IN)  # #33
    assert spec.CBORE_DIA == pytest.approx(0.25 * IN)
    assert (spec.CBORE_DIA_PLACES, spec.CBORE_DEPTH_PLACES) == (2, 3)
    assert spec.CBORE_DEPTH == pytest.approx(0.108 * IN)
    assert spec.WEB == pytest.approx(0.100 * IN)


def test_walls_hold_at_the_worst_case_the_sheet_prints() -> None:
    """Rule 17: the web and both rings, recomputed from the printed rows."""
    od_min = spec.OD - _band(spec.OD_PLACES)
    web_min = (
        (spec.LENGTH - _band(spec.LENGTH_PLACES))
        - (spec.PILOT_DEPTH + _band(spec.PILOT_DEPTH_PLACES))
        - (spec.CBORE_DEPTH + _band(spec.CBORE_DEPTH_PLACES))
    )
    pilot_wall = (od_min - (spec.BORE_DIA + max(spec.BORE_BAND))) / 2.0
    cbore_wall = (od_min - (spec.CBORE_DIA + _band(spec.CBORE_DIA_PLACES))) / 2.0
    assert spec.WEB_MIN == pytest.approx(web_min)
    assert spec.PILOT_WALL_WORST == pytest.approx(pilot_wall)
    assert spec.CBORE_WALL_WORST == pytest.approx(cbore_wall)
    # .080 web (exactly the target), .0885 (the +.003 pilot) and .085 rings.
    assert web_min == pytest.approx(0.080 * IN, abs=1e-9)
    assert pilot_wall == pytest.approx(0.0885 * IN, abs=1e-9)
    assert cbore_wall == pytest.approx(0.085 * IN, abs=1e-9)
    for wall in (web_min, pilot_wall, cbore_wall):
        assert wall >= WALL_TARGET_MM - 1e-9


def test_a_looser_length_row_refuses_the_thin_web(monkeypatch) -> None:
    assert _fresh_spec().WEB_MIN == pytest.approx(spec.WEB_MIN)
    import _printed_tolerance

    real = _printed_tolerance.printed_deviations

    def looser_two_place_row(value, places, limits=None, **kwargs):
        if places == 2:  # the O.D. and the length
            return (-0.3, 0.3)
        return real(value, places, limits, **kwargs)

    monkeypatch.setattr(_printed_tolerance, "printed_deviations", looser_two_place_row)
    with pytest.raises(AssertionError, match="web"):
        _fresh_spec()


def test_the_bonded_pilot_clears_the_journal_inside_641_gap_fill() -> None:
    """Codjiflo on #3493: the journal is itself turned to the bush's reamed
    bore, so the journal this pilot meets is that bore's analysis band less
    the pair's modelled running clearance, .2480-.2493, not the journal's own
    g6 band."""
    bush_bore = (
        bush.BORE_DIA + min(bush.BORE_DIA_LIMITS),
        bush.BORE_DIA + max(bush.BORE_DIA_LIMITS),
    )
    running = (
        bush_bore[0] - (knob_shaft.JOURNAL_DIA + max(knob_shaft.JOURNAL_DIA_BAND)),
        bush_bore[1] - (knob_shaft.JOURNAL_DIA + min(knob_shaft.JOURNAL_DIA_BAND)),
    )
    assert running == pytest.approx((0.0002 * IN, 0.0010 * IN))
    fitted = (bush_bore[0] - running[1], bush_bore[1] - running[0])
    assert spec.JOURNAL_FITTED == pytest.approx(fitted)
    assert fitted == pytest.approx((0.2480 * IN, 0.2493 * IN))
    tightest = (spec.BORE_DIA + min(spec.BORE_BAND)) - fitted[1]
    loosest = (spec.BORE_DIA + max(spec.BORE_BAND)) - fitted[0]
    assert 0.0 < tightest <= loosest <= spec.LOCTITE_641_GAP_MAX == 0.15
    assert spec.BORE_JOURNAL_CLEARANCE == pytest.approx((tightest, loosest))


def test_cup_bore_refuses_binding_on_the_actual_journal(monkeypatch) -> None:
    assert spec.BORE_JOURNAL_CLEARANCE == pytest.approx((0.01778, 0.127))
    # The modelled pilot (.0007-.0050 on the fitted journal) lies inside the
    # printed clearance, and that inside LOCTITE 641's fill: one more
    # thousandth on the printed range passes it.
    assert min(spec.PILOT_CLEARANCE) <= min(spec.BORE_JOURNAL_CLEARANCE)
    assert max(spec.BORE_JOURNAL_CLEARANCE) <= max(spec.PILOT_CLEARANCE) + 1e-9
    assert max(spec.PILOT_CLEARANCE) <= spec.LOCTITE_641_GAP_MAX
    assert max(spec.PILOT_CLEARANCE) + 0.0254 > spec.LOCTITE_641_GAP_MAX
    monkeypatch.setattr(knob_shaft, "JOURNAL_DIA_BAND", (0.030, 0.0))
    with pytest.raises(AssertionError, match="bore binds"):
        _fresh_spec()


def test_the_front_facing_sets_the_float_on_every_stack() -> None:
    """Rule 19: the supplied pilot covers the entire fitted range with facing
    stock to spare (owner ruling 2026-12-13, Option C): the fitter faces
    .008-.052 off the front and leaves .113-.151."""
    assert spec.PILOT_DEPTH_FITTED == pytest.approx(
        knob_shaft.JOURNAL_STANDOUT - knob_shaft.END_FLOAT
    )
    assert tuple(v / IN for v in spec.FACING_REMOVAL) == pytest.approx((0.008, 0.052))
    assert tuple(v / IN for v in spec.PILOT_DEPTH_FITTED_RANGE) == pytest.approx(
        (0.113, 0.151)
    )
    assert spec.PILOT_DEPTH_MIN > spec.PILOT_DEPTH_FITTED_RANGE[1]
    assert (spec.PILOT_DEPTH_MIN - spec.PILOT_DEPTH_FITTED_RANGE[1]) / IN == pytest.approx(
        0.006
    )
    assert spec.PILOT_DEPTH_FITTED_RANGE[0] >= spec.PILOT_DEPTH_FITTED_FLOOR


def test_a_shallow_supplied_pilot_refuses(monkeypatch) -> None:
    # A stand-out stack .040 wider than the supplied pilot can take up.
    monkeypatch.setattr(
        knob_shaft,
        "JOURNAL_STANDOUT_BAND",
        knob_shaft.JOURNAL_STANDOUT_BAND + 0.040 * IN,
    )
    with pytest.raises(AssertionError, match="shallower"):
        _fresh_spec()


def test_a_supplied_pilot_under_fitted_upper_limit_refuses(monkeypatch) -> None:
    # Even when nominal facing stays positive, a minimum supplied pilot under
    # the printed fitted range's upper limit is refused (rules 19, 21).
    monkeypatch.setattr(
        knob_shaft,
        "JOURNAL_STANDOUT_BAND",
        knob_shaft.JOURNAL_STANDOUT_BAND + 0.007 * IN,
    )
    with pytest.raises(AssertionError, match="fitted range"):
        _fresh_spec()


def test_the_screw_engages_the_journal_tap_and_never_bottoms() -> None:
    """Rule 18 at the worst case: the shortest screw through the thickest
    web, less the tap mouth's first thread and break and the screw's point."""
    engagement = (
        screw.LENGTH
        - screw.LENGTH_MINUS
        - spec.WEB_MAX
        - (screw.PITCH + knob_shaft.EDGE_BREAK_MAX)
        - 2.0 * screw.PITCH
    )
    assert spec.SCREW_ENGAGEMENT_MIN == pytest.approx(engagement)
    assert engagement / screw.MAJOR_DIA >= 1.5
    assert spec.SCREW_ENGAGEMENT_MIN_D == pytest.approx(1.877, abs=1e-3)
    reach = screw.LENGTH - spec.WEB_MIN
    assert reach == pytest.approx(0.295 * IN, abs=1e-9)
    assert knob_shaft.REAR_TAP_FULL_THREAD_MIN - reach == pytest.approx(
        0.045 * IN, abs=1e-9
    )


def test_the_head_seats_on_the_web_inside_the_pocket() -> None:
    hole_min = spec.CLEAR_HOLE_DIA
    hole_max = spec.CLEAR_HOLE_DIA + drilled_oversize_mm(unit=spec.UNIT)
    assert hole_min - 1.3 * screw.MAJOR_DIA == pytest.approx(
        spec.HOLE_FILLET_CLEARANCE_MIN
    )
    assert spec.HOLE_FILLET_CLEARANCE_MIN > 0.0
    assert spec.HEAD_BEARING_LAND == pytest.approx((screw.HEAD_DIA - hole_max) / 2.0)
    assert spec.HEAD_BEARING_LAND > 0.0
    cbore_min = spec.CBORE_DIA - _band(spec.CBORE_DIA_PLACES)
    assert (cbore_min - screw.HEAD_DIA) / 2.0 == pytest.approx(0.050 * IN, abs=1e-9)
    depth_min = spec.CBORE_DEPTH - _band(spec.CBORE_DEPTH_PLACES)
    assert depth_min - screw.HEAD_H == pytest.approx(0.020 * IN, abs=1e-9)
    # The screw's clearance drill is the #2 close fit, never the tap drill.
    assert spec.CLEAR_HOLE_DIA > TAP_DRILL_MM[knob_shaft.REAR_TAP_THREAD]


def test_the_part_volume_is_the_turned_cup_less_the_web_drill() -> None:
    r = spec.OD / 2.0
    turned = math.pi * (
        r**2 * spec.LENGTH
        - (spec.BORE_DIA / 2.0) ** 2 * spec.PILOT_DEPTH
        - (spec.CBORE_DIA / 2.0) ** 2 * spec.CBORE_DEPTH
    )
    assert part.V_TURNED == pytest.approx(turned)
    # Each floor arc's spandrel, by Pappus at its centroid.
    corners = 0.0
    for radius, wall_r in (
        (spec.PILOT_FLOOR_R_MAX, spec.BORE_DIA / 2.0),
        (spec.POCKET_FLOOR_R_MAX, spec.CBORE_DIA / 2.0),
    ):
        centroid = wall_r - radius * (10.0 - 3.0 * math.pi) / (3.0 * (4.0 - math.pi))
        corners += (1.0 - math.pi / 4.0) * radius**2 * 2.0 * math.pi * centroid
    assert part.V_CORNERS == pytest.approx(corners)
    assert part.V_CUP == pytest.approx(
        turned - math.pi * (spec.CLEAR_HOLE_DIA / 2.0) ** 2 * spec.WEB + corners
    )


def test_registry_row_is_the_turned_brass_mha_157() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == "MHA-PD-16"
    assert int(row["quantity"]) == 1
    assert "C36000" in row["material_specification"]
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"
    process = row["process"]
    assert "#33" in process and "LOCTITE 641" in process
    assert "spring-pin" not in process


def _plane_face(normal: tuple[float, float, float], offset_mm: float):
    from _gtol_face import SURFACE_PLANE, FaceGeometry

    point = tuple(value * offset_mm / 1000 for value in normal)
    return FaceGeometry(None, SURFACE_PLANE, (*normal, *point), normal, ())


def _cylinder_face(dia_mm: float, y_span_mm: tuple[float, float] | None = None):
    from _gtol_face import SURFACE_CYLINDER, FaceGeometry

    r_m = dia_mm / 2000
    box = (
        ()
        if y_span_mm is None
        else (-r_m, y_span_mm[0] / 1000, -r_m, r_m, y_span_mm[1] / 1000, r_m)
    )
    return FaceGeometry(
        None, SURFACE_CYLINDER, (0.0, 0.0, 0.0, 0.0, 1.0, 0.0, r_m), None, box
    )


def test_each_declared_cup_face_has_exactly_one_owner() -> None:
    import export_features

    selectors = export_features.feature_selectors("pd_transgear_knob_cup")
    faces = {
        "front_face": [_plane_face((0.0, -1.0, 0.0), 0.0)],
        "rear_face": [_plane_face((0.0, 1.0, 0.0), spec.LENGTH)],
        "outside": [_cylinder_face(spec.OD, (0.0, spec.LENGTH))],
        "pilot": [
            _cylinder_face(
                spec.BORE_DIA, (0.0, spec.PILOT_DEPTH - spec.PILOT_FLOOR_R_MAX)
            ),
            _plane_face((0.0, -1.0, 0.0), -spec.PILOT_DEPTH),
        ],
        "web_hole": [
            _cylinder_face(
                spec.CLEAR_HOLE_DIA,
                (spec.PILOT_DEPTH, spec.LENGTH - spec.CBORE_DEPTH),
            )
        ],
        "pocket": [
            _cylinder_face(
                spec.CBORE_DIA,
                (
                    spec.LENGTH - spec.CBORE_DEPTH + spec.POCKET_FLOOR_R_MAX,
                    spec.LENGTH,
                ),
            ),
            _plane_face((0.0, 1.0, 0.0), spec.LENGTH - spec.CBORE_DEPTH),
        ],
    }
    assert set(selectors) == set(faces)
    for name, geometries in faces.items():
        for face in geometries:
            owners = [
                owner
                for owner, specs in selectors.items()
                if any(selector.matches(face) for selector in specs)
            ]
            assert owners == [name]


def test_declarations_print_the_sheets_bands_and_supply_sizes() -> None:
    import export_features

    manifest = export_features.requirement_manifest("pd_transgear_knob_cup")
    features = manifest["features"]

    def inch(values: list[float]) -> list[float]:
        return [round(value / IN, 4) for value in values]

    assert inch(features["outside"]["dia"]) == [0.43, 0.45]
    assert inch(features["rear_face"]["length"]) == [0.36, 0.38]
    assert round(features["pilot"]["dia_ref"] / IN, 4) == 0.25
    assert "dia" not in features["pilot"]
    assert inch(features["pilot"]["depth"]) == [0.157, 0.167]
    assert inch(features["pilot"]["diametral_clearance"]) == [0.0005, 0.005]
    assert inch([features["pilot"]["corner_radius_max"]]) == [0.005]
    assert inch(features["web_hole"]["dia"]) == [0.113, 0.117]
    assert inch(features["pocket"]["dia"]) == [0.24, 0.26]
    assert inch(features["pocket"]["depth"]) == [0.103, 0.113]
    assert inch([features["pocket"]["corner_radius_max"]]) == [0.01]
    # Note 1: length and pilot depth are supply sizes; the front face is
    # faced at MHA-PD-00 to the fitted pilot depth.
    assert features["rear_face"]["supply"] and features["pilot"]["supply"]
    assert features["front_face"]["faced_at"] == "assembly"
    assert manifest["notes"]["manufacturing"] == drawing.NOTES_TEXT.splitlines()
    assert not any(
        line.startswith("NOTES:") for line in manifest["notes"]["manufacturing"]
    )


def test_the_travelers_name_the_assembly_steps_they_leave_work_for():
    # The cup's and the bush's travelers print MHA-PD-00's step numbers as
    # text; they must follow the assembly sequence when steps are inserted.
    # The cup's also names the bush's ream, after which the MHA-PD-08 journal
    # its pilot is fitted to can be turned (codjiflo r2 on #3493).
    import re

    import pd_paper_drive_assembly_steps as steps

    process = Path(__file__).resolve().parents[1] / "process"
    for stem, keys in (
        ("pd_transgear_knob_cup", ("pin-pressed", "knob-stack-fitted")),
        ("pd_transgear_knob_bush", ("pin-pressed",)),
    ):
        text = "".join(
            path.read_text(encoding="utf-8")
            for path in (
                process / stem / "plan.toml",
                *(process / stem).glob("diagrams/*.svg"),
            )
        )
        cited = set(re.findall(r"MHA-PD-00 step (\d+)", text))
        assert cited == {str(steps.step_number(key)) for key in keys}, stem


def test_the_cup_travelers_pilot_gauge_bands_follow_the_spec():
    # Op 70 and Op 170 declare their pin and micrometer bands as numbers (a
    # list binding cannot add the pin set's step to a key); they must follow
    # PILOT_CLEARANCE, BORE_BAND and the journal as fitted to the bush
    # (codjiflo r2 on #3493).
    import tomllib

    step = 0.001 * IN  # the pin set's step
    plan = tomllib.loads(
        (Path(__file__).resolve().parents[1] / "process" / "pd_transgear_knob_cup"
         / "plan.toml").read_text(encoding="utf-8")
    )
    parameters = plan["parameters"]
    go_pin = parameters["pilot_go_pin_in"] * IN
    over_journal_max = parameters["pilot_pin_over_journal_max_in"] * IN
    assert go_pin == pytest.approx(spec.BORE_DIA)
    assert over_journal_max == pytest.approx(max(spec.PILOT_CLEARANCE) - step)
    largest_pass = max(max(spec.JOURNAL_FITTED) + over_journal_max, spec.BORE_MAX)
    top_pin = math.floor(largest_pass / step + 1e-6) * step + step
    checks = [
        check
        for setup in plan["setups"]
        for operation in setup["operations"]
        for check in operation.get("gauge_checks", [])
        if isinstance(check, dict) and not isinstance(check["band_mm"], str)
    ]
    pins = [check["band_mm"] for check in checks if check["gauge"] == "pin-gauges"]
    micrometers = [check["band_mm"] for check in checks if check["gauge"] == "micrometers"]
    assert len(pins) == 2 and len(micrometers) == 1
    for band in pins:
        assert band == pytest.approx([go_pin, top_pin])
    assert micrometers[0] == pytest.approx([min(spec.PILOT_CLEARANCE), over_journal_max])


# State walk of Setup 2's head pocket, Ops 120-150 (cad/process/README.md,
# "State walk for step order"; Tailstock thrust, standing page, owner ruling
# 2026-12-06). The cup sits in the jaws with nothing behind it, so the end
# mill's thrust may push it back or tip it. The walk acts the printed ops in
# order on a model of the cup: the rear face's Z and its tilt at three places
# round the rim, the pocket floor's depth at those places, Zr and the
# chucking it was taken in. Each op's preconditions are asserted, and Op 150
# runs only the branches its printed text gives.
_POCKET = spec.CBORE_DEPTH / IN
_POCKET_BAND = (spec.CBORE_DEPTH_MIN / IN, spec.CBORE_DEPTH_MAX / IN)


def _regrip_ops() -> list[dict]:
    import tomllib
    import _process_plans

    plan_file = Path(__file__).resolve().parents[1] / "process" / "pd_transgear_knob_cup" / "plan.toml"
    plan = _process_plans.resolve_plan_refs(
        tomllib.loads(plan_file.read_text(encoding="utf-8")), plan_file
    )
    setup = next(s for s in plan["setups"] if s["title"].startswith("Turned round"))
    return setup["operations"]


def _walk_pocket(
    ops: list[dict], push: float = 0.0, tip: float = 0.0, error: float = 0.0
) -> tuple[str, list[float]]:
    """Act Ops 120-150 on a cup that the first plunge pushes back ``push``
    and tips ``tip`` (the rim's three places move -tip, 0, +tip), the quill
    zeroed ``error`` off (a plunge that cuts ``error`` deeper). Return the
    outcome ("accepted" or "scrapped") and the floor's three depths."""
    lo, hi = _POCKET_BAND
    start = next(i for i, op in enumerate(ops) if "as Zr" in op.get("instruction", ""))
    leaf_op = next(
        i for i, op in enumerate(ops) if "AR's tip to Zr" in op.get("instruction", "")
    )
    state = {"chucking": 1, "face": 0.0, "rim": [0.0, 0.0, 0.0], "depth": [0.0] * 3,
             "zr": None, "zr_chucking": None, "same": True, "reading": 0.0}
    index = start
    for _ in range(20):
        if index >= len(ops):
            return "accepted", state["depth"]
        op, index = ops[index], index + 1
        text = op.get("instruction", "")
        if "as Zr" in text:
            assert text.startswith("Chuck it again as Op 80") and "Spindle stopped" in text
            state["zr"], state["zr_chucking"] = state["face"] + state["rim"][0], state["chucking"]
        elif op.get("tool") == "endmill-1-4":
            # Zr is taken in this chucking before the thrust that may move it.
            assert state["zr_chucking"] == state["chucking"]
            assert "touches the rear face and zero the quill scale there" in text
            assert "{{cad.pocket_depth_in:.3dot}}" in text and "by hand" in text
            end = state["face"] - _POCKET - error
            state["face"] -= push
            state["rim"] = [-tip, 0.0, tip]
            state["depth"] = [state["face"] + r - end for r in state["rim"]]
        elif index - 1 == leaf_op:
            assert text.startswith("Spindle stopped") and "three places" in text
            # The leaf compares against a Zr taken in the chucking it reads.
            assert state["zr_chucking"] == state["chucking"], "stale Zr"
            state["same"] = all(
                abs(state["face"] + r - state["zr"]) < 1e-6 for r in state["rim"]
            )
            state["reading"] = state["depth"][1]  # the depth rod beside the #33 hole
        elif text.startswith("If the leaf in Op 110"):
            out = not lo - 1e-6 <= state["reading"] <= hi + 1e-6
            if state["same"] and not (out and "or the depth is out of band" in text):
                continue
            depths = state["depth"]  # read at three places round the #33 hole
            if all(lo - 1e-6 <= d <= hi + 1e-6 for d in depths):
                assert "All in band: on to Setup 3" in text
                return "accepted", depths
            if any(d > hi + 1e-6 for d in depths):
                assert "scrapped, not reworked" in text
                return "scrapped", depths
            if not state["same"] and "chuck it again as Op 80" in text:
                state["chucking"] += 1
                state["face"], state["rim"] = 0.0, [0.0, 0.0, 0.0]
                if "take a new Zr as Op 90" in text:
                    state["zr"], state["zr_chucking"] = state["face"], state["chucking"]
            assert "shallowest reading's shortfall" in text
            # The end mill's end meets the floor's highest point; it plunges on
            # by the shallowest reading's shortfall from the aim.
            floor = [state["face"] + r - d for r, d in zip(state["rim"], depths)]
            end = max(floor) - (_POCKET - min(depths))
            state["depth"] = [
                max(d, state["face"] + r - end) for r, d in zip(state["rim"], depths)
            ]
            assert "do Op 110 again" in text
            index = leaf_op
    raise AssertionError("Ops 140-150 never end")


@pytest.mark.parametrize(
    ("push", "tip", "error", "outcome"),
    [
        (0.0, 0.0, 0.0, "accepted"),  # pass
        (0.004, 0.0, 0.0, "accepted"),  # pushed, the depth still in band
        (0.008, 0.0, 0.0, "accepted"),  # pushed short: re-chuck, new Zr, plunge on
        (0.0, 0.003, 0.0, "accepted"),  # tipped, every reading in band
        (0.002, 0.004, 0.0, "accepted"),  # tipped short: plunged on square
        (0.0, 0.0, -0.007, "accepted"),  # held but short: plunge on in place
        (0.0, 0.0, 0.007, "scrapped"),  # over .113
    ],
)
def test_the_pocket_steps_end_in_band_or_scrap_on_every_path(push, tip, error, outcome):
    result, depths = _walk_pocket(_regrip_ops(), push, tip, error)
    assert result == outcome
    if outcome == "accepted":
        lo, hi = _POCKET_BAND
        assert all(lo - 1e-6 <= d <= hi + 1e-6 for d in depths), depths


# The negative controls: the walk refuses the remedy text Codjiflo r1 on
# #4199 found wrong.
_OLD_REMEDY = (
    "If the leaf in Op 110 dragged looser or tighter anywhere (the cup was "
    "pushed in or tipped): read the pocket's depth at three places round the "
    "#33 hole. If over {{cad.pocket_depth_max_in:.3dot}} anywhere: scrapped, "
    "not reworked; make another from Setup 1. If short of "
    "{{cad.pocket_depth_min_in:.3dot}} anywhere, and over nowhere: the end "
    "mill's end on the floor, the quill zeroed there, plunge on as Op 100 by "
    "the shallowest reading's shortfall from {{cad.pocket_depth_in:.3dot}}; "
    "then do Op 110 again."
)


def _with_remedy(text: str) -> list[dict]:
    ops = _regrip_ops()
    remedy = next(op for op in ops if op.get("instruction", "").startswith("If the leaf"))
    remedy["instruction"] = text
    return ops


def test_the_walk_refuses_a_re_chuck_without_a_new_zr():
    remedy = next(op for op in _regrip_ops() if op.get("instruction", "").startswith("If the leaf"))
    ops = _with_remedy(remedy["instruction"].replace(" and take a new Zr as Op 90", ""))
    with pytest.raises(AssertionError, match="stale Zr"):
        _walk_pocket(ops, push=0.008)


@pytest.mark.parametrize(
    ("push", "tip", "error"),
    [(0.0, 0.0, -0.007), (0.002, 0.004, 0.0)],
)
def test_the_walk_refuses_the_leaf_only_in_place_remedy(push, tip, error):
    """Codjiflo r1 on #4199: gated on the leaf alone, a cup that held but is
    short is let through; plunged on still tipped, a salvageable cup goes
    over .113."""
    with pytest.raises(AssertionError):
        _check_accepted(_with_remedy(_OLD_REMEDY), push, tip, error)


def _check_accepted(ops: list[dict], push: float, tip: float, error: float) -> None:
    result, depths = _walk_pocket(ops, push, tip, error)
    lo, hi = _POCKET_BAND
    assert result == "accepted" and all(lo - 1e-6 <= d <= hi + 1e-6 for d in depths)


def test_the_cup_traveler_binds_drill_depths_from_mm_parameters() -> None:
    """#3430 item 5: Op 40 (#33 web drill) and Op 50 (B pilot drill) bind
    their hole_depth_mm (and sizing.depth_mm) to authored _mm parameters
    instead of repeating _in parameters as literals."""
    import tomllib

    plan = tomllib.loads(
        (
            Path(__file__).resolve().parents[1]
            / "process"
            / "pd_transgear_knob_cup"
            / "plan.toml"
        ).read_text(encoding="utf-8")
    )
    params = plan["parameters"]
    assert "web_drill_depth_in" not in params
    assert "pilot_drill_depth_in" not in params
    web_mm = params["web_drill_depth_mm"]
    pilot_mm = params["pilot_drill_depth_mm"]
    assert spec.LENGTH - spec.CBORE_DEPTH < web_mm < params["part_off_in"] * IN
    # B drill's lips zeroed on #33 rim: full diameter runs pilot_mm less half
    # the 118 deg cone on (#33 dia); point ends above pilot floor.
    b_point_mm = 0.5 * 6.0452 / math.tan(math.radians(59.0))
    c33_cone_mm = 0.5 * spec.CLEAR_HOLE_DIA / math.tan(math.radians(59.0))
    assert pilot_mm + (b_point_mm - c33_cone_mm) < spec.PILOT_DEPTH
    setup1 = plan["setups"][0]["operations"]
    drill33 = next(op for op in setup1 if op.get("tool") == "drill-33")
    drill_b = next(op for op in setup1 if op.get("tool") == "drill-b")
    assert drill33["hole_depth_mm"] == "{{process.web_drill_depth_mm}}"
    assert drill33["sizing"]["depth_mm"] == "{{process.web_drill_depth_mm}}"
    assert drill_b["hole_depth_mm"] == "{{process.pilot_drill_depth_mm}}"


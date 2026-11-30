"""Offline contracts for the transgear thumbnut (MHA-PD-13) part and drawing."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import _config
import _hole_spec
import build_pd_transgear_thumbnut as part
import draw_pd_transgear_thumbnut as drawing
import pd_transgear_thumbnut_spec as spec
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _layout_geometry import LeaderSegment, find_leader_leader_crossings
from _drawing_registry import DRAWINGS_BY_NAME
from _printed_tolerance import angular_band_deg, printed_band_mm
from _test_stubbed_build import offline_adapter, stub_seat

# The B landscape template's inner border, left edge (sheet metres).
SHEET_INNER_LEFT = 0.0127


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-thumbnut.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-thumbnut.pdf")
    assert (
        DRAWINGS_BY_NAME["pd_transgear_thumbnut"].script
        == Path(drawing.__file__).resolve()
    )
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_has_one_view_and_model_places() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    # The cone half-angle folds into the countersink callout's "X 90°".
    assert set(drawing.FACE_KEEP) | set(drawing.SECTION_KEEP) == marked - {
        "CountersinkHalfAngle"
    }
    assert not set(drawing.FACE_KEEP) & set(drawing.SECTION_KEEP)
    assert set(drawing.DRAWING_PRECISION_BY_NAME) == marked
    assert {
        (feature, name)
        for feature, names in spec.DRAWING_PRECISION.items()
        for name in names
    } == {
        (feature, name)
        for feature, names in spec.DRAWING_DIMENSIONS.items()
        for name in names
    }
    # The knurl callout rides on a dimension the section prints.
    assert set(drawing.DIMENSION_CALLOUTS_ABOVE) <= set(drawing.SECTION_KEEP)


def test_actual_entry_cones_carry_model_owned_controls() -> None:
    # Machinist review: the 45° ±0.5° half-angle named no mate, so the title
    # block's angular row governs it; only the MAX diameter is model-owned.
    assert model_toleranced_dimensions(part) == {}
    assert spec.CSK_HALF_ANGLE_MIN == pytest.approx(
        spec.CSK_HALF_ANGLE_DEG - angular_band_deg()
    )
    # Round 6: one MAX the part authors as text; SolidWorks' native swTolMAX
    # printed a lowercase "max.".
    assert spec.CSK_DIA_TOL_TYPE == 0
    assert spec.CSK_DIA_SUFFIX == " MAX"
    # Machinist review: a thread-entry chamfer's MAX needs few places (.XX).
    assert spec.CSK_DIA_PLACES == 2
    assert spec.DRAWING_DIMENSIONS["CountersinkProfile"] == {
        "CountersinkDia", "CountersinkHalfAngle",
    }


def test_countersink_prints_in_symbol_form_with_its_included_angle() -> None:
    # Rule 26: size, then angle, with the countersink symbol; no separate
    # half-angle dimension and no words for the countersink.
    assert drawing.DIMENSION_PREFIXES["CountersinkDia"] == "<HOLE-SINK><MOD-DIAM>"
    assert drawing.DIMENSION_SUFFIXES["CountersinkDia"] == " MAX X 90°"
    assert drawing.DIMENSION_CALLOUTS_BELOW == {"CountersinkDia": "BOTH ENDS"}
    assert "CountersinkHalfAngle" not in drawing.SECTION_KEEP


def _thumbnut_spec_with(monkeypatch, module, name: str, value):
    """A fresh execution of the thumbnut spec with one upstream value patched:
    the spec's own gate is observed, not re-derived here."""
    monkeypatch.setattr(module, name, value)
    fresh_spec = importlib.util.spec_from_file_location(
        "_thumbnut_perturbed", spec.__file__
    )
    fresh = importlib.util.module_from_spec(fresh_spec)
    fresh_spec.loader.exec_module(fresh)
    return fresh


def test_walls_over_the_thread_refuse_a_larger_thread(monkeypatch) -> None:
    # Positive control: the actual 1/4-20 major re-executes clean, the waist
    # over the floor and every other wall over the target.
    clean = _thumbnut_spec_with(
        monkeypatch, _hole_spec, "THREAD_MAJOR_MM", dict(_hole_spec.THREAD_MAJOR_MM)
    )
    for name, (_nominal, worst) in clean.WALLS.items():
        floor = clean.WALL_FLOOR_MM if name == clean.WAIST_WALL else clean.WALL_TARGET_MM
        assert worst >= floor, name
    # A deliberately oversized thread crosses the waist's legal wall floor.
    majors = dict(_hole_spec.THREAD_MAJOR_MM)
    majors[spec.THREAD] = 7.0
    with pytest.raises(AssertionError, match="waist"):
        _thumbnut_spec_with(monkeypatch, _hole_spec, "THREAD_MAJOR_MM", majors)


def test_the_seat_face_bears_on_the_collar_pilot(monkeypatch) -> None:
    """R9-70: the nut seats on MHA-PD-22's faced pilot, not on the T24: its seat
    bears on the pilot's annulus outside the rear countersink and its seat Ø
    covers the pilot all round, at the printed worst case."""
    import pd_transgear_drive_collar_spec as collar

    pilot_min = collar.PILOT_DIA + min(collar.PILOT_DIA_BAND)
    assert collar.NUT_PILOT_BEARING_WORST == pytest.approx(
        (pilot_min - spec.CSK_DIA) / 2.0
    )
    assert collar.NUT_PILOT_BEARING_WORST > 1.5
    assert collar.NUT_SEAT_OVER_PILOT_WORST > 0.0
    # A rear countersink as wide as the pilot leaves the nut nothing to bear on.
    monkeypatch.setattr(spec, "CSK_DIA", collar.PILOT_DIA)
    fresh_spec = importlib.util.spec_from_file_location(
        "_collar_perturbed", collar.__file__
    )
    fresh = importlib.util.module_from_spec(fresh_spec)
    with pytest.raises(AssertionError, match="countersink swallows the pilot"):
        fresh_spec.loader.exec_module(fresh)


def test_countersinks_take_no_more_thread_than_the_engagement_deducts() -> None:
    """Actual MAX cone and the smallest printed half-angle charge both ends."""
    assert spec.CSK_DIA == pytest.approx(6.858)  # .27
    rear = (spec.CSK_DIA - spec.TAP_DRILL_DIA) / (
        2.0 * math.tan(math.radians(spec.CSK_HALF_ANGLE_MIN))
    )
    assert rear == pytest.approx(spec.REAR_THREAD_LOSS)
    deepest_floor = spec.DISH_DEPTH + printed_band_mm(spec.DISH_DEPTH_PLACES, unit=spec.UNIT)
    front = deepest_floor + rear
    assert front > rear
    assert front <= spec.FRONT_THREAD_LOSS + 1e-9


def _outside_every_countersink(point: tuple[float, float]) -> bool:
    """Whether a profile point (radius, y) survives the drill and both
    countersinks: on neither cone's side of the printed MAX Ø."""
    radius, _y = point
    return radius > spec.CSK_DIA / 2.0 > spec.TAP_DRILL_DIA / 2.0


def test_the_dish_ends_on_its_floor_at_every_printed_size() -> None:
    """Machinist review of 6de7230aa (blocker): Ø15.0 and a 1.2 depth to a
    point on the axis inside the tap drill left the sloping recess ending
    wherever the Ø6.75 MAX countersink met it.  The recess now ends on a flat
    floor whose edge Ø the model carries and the section prints; the
    countersink is cut inside that floor at every printed size; and the
    depth runs from the rim's edge to the floor's, both edges the finished
    nut keeps."""
    assert {"DishDia", "DishFloorDia", "DishDepth"} == spec.DRAWING_DIMENSIONS[
        "DishProfile"
    ]
    assert {"DishDia", "DishFloorDia", "DishDepth"} <= set(drawing.SECTION_KEEP)
    # Title-block .XX: the band the margins below are judged at.
    assert drawing.DRAWING_PRECISION_BY_NAME["DishFloorDia"] == 2
    assert spec.dish_floor_margins(
        spec.DISH_DIA, spec.DISH_FLOOR_DIA, spec.DISH_DEPTH, spec.CSK_DIA
    ) == pytest.approx(
        {
            "floor land outside the countersink": (8.89 - 0.254 - 6.858) / 2.0,
            "cone from the rim to the floor": (14.986 - 0.254 - 8.89 - 0.254) / 2.0,
            "floor below the rim": 1.016 - 0.254,
        }
    )
    rim, floor = spec.DISH_RIM_CORNER, spec.DISH_FLOOR_CORNER
    assert rim == pytest.approx((spec.DISH_DIA / 2.0, spec.RIM_Y))
    assert floor == pytest.approx((spec.DISH_FLOOR_DIA / 2.0, spec.DISH_FLOOR_Y))
    assert rim[1] - floor[1] == pytest.approx(spec.DISH_DEPTH)
    band = printed_band_mm(spec.DISH_FLOOR_DIA_PLACES, unit=spec.UNIT)
    assert _outside_every_countersink((floor[0] - band / 2.0, floor[1]))
    assert _outside_every_countersink(rim)
    # Negative controls: the 6de7230aa depth ran to the axis, inside the
    # drill; a floor no wider than the countersink lets it cut the cone.
    assert not _outside_every_countersink((0.0, spec.RIM_Y - 1.2))
    narrow = spec.dish_floor_margins(
        spec.DISH_DIA, spec.CSK_DIA, spec.DISH_DEPTH, spec.CSK_DIA
    )
    assert narrow["floor land outside the countersink"] < 0.0


def test_the_dish_dimensions_stack_clear_of_each_other_and_the_rim() -> None:
    """The rim's diameters nest left of the rim (each one's extension lines
    inside the next one's dimension line), and the dish depth's text stands
    clear of its rim extension line instead of on it, as the 6de7230aa 1.2
    did."""
    from _layout_geometry import estimate_text_box

    keep = drawing.SECTION_KEEP
    rim_x = drawing._section_x(spec.OVERALL_LENGTH)
    assert rim_x == pytest.approx(drawing.RIM_X)
    assert keep["HeadDia"][0] < keep["DishDia"][0] < keep["DishFloorDia"][0] < rim_x

    def box(text: str, anchor: tuple[float, float], reference: int = 2):
        found = estimate_text_box(text, anchor=anchor, height=0.0035, reference=reference)
        assert found is not None
        return found

    # The knurl's text, widest row, ends left of the dish diameter's line and
    # clear of the face view; the dish values clear each other's lines.
    knurl = box(drawing.KNURL_CALLOUT, keep["HeadDia"], reference=5)
    assert 1.15 * (knurl.xmax - keep["HeadDia"][0]) < keep["DishDia"][0] - keep["HeadDia"][0]
    face_right = drawing.FACE_CENTER[0] + drawing.HALF_HEAD
    assert keep["HeadDia"][0] - 1.15 * (keep["HeadDia"][0] - knurl.xmin) > face_right + 0.003
    assert box("Ø.59", keep["DishDia"]).xmax < keep["DishFloorDia"][0] - 0.002
    assert box("Ø.35", keep["DishFloorDia"]).xmin > keep["DishDia"][0] + 0.002
    # The stagger keeps the dish values off the axis centreline and inside
    # their own spans.
    for name, dia in (("DishDia", spec.DISH_DIA), ("DishFloorDia", spec.DISH_FLOOR_DIA)):
        offset = abs(keep[name][1] - drawing.SECTION_CENTER[1])
        assert 0.004 < offset < dia * drawing._S / 2000.0 - 0.003, name

    assert box("1.0", keep["DishDepth"]).xmax < rim_x
    assert keep["DishDepth"][1] < drawing.HEAD_BOTTOM - 0.010
    # Negative control: the 6de7230aa anchor on the rim face.
    assert box("1.0", (rim_x, keep["DishDepth"][1])).xmax > rim_x


def test_the_knurl_puts_crests_on_the_section_plane() -> None:
    """Section A-A is the Front plane: both of its sides must cut a crest, or
    the knurl diameter has no edge to print on."""
    root, flank_a, flank_b = part.knurl_seed_points()
    root_angle = math.atan2(root[1], root[0])
    pitch = 2.0 * math.pi / spec.KNURL_TEETH
    crests = {
        round(math.degrees(root_angle + k * pitch + side * pitch / 2.0), 6) % 360.0
        for k in range(spec.KNURL_TEETH)
        for side in (-1, 1)
    }
    assert {0.0, 180.0} <= crests
    assert math.hypot(*root) == pytest.approx(spec.KNURL_ROOT_DIA / 2.0)
    # Each flank passes through its crest on the knurl diameter.
    for flank, crest_angle in (
        (flank_a, root_angle - pitch / 2.0),
        (flank_b, root_angle + pitch / 2.0),
    ):
        crest = (
            spec.HEAD_DIA / 2.0 * math.cos(crest_angle),
            spec.HEAD_DIA / 2.0 * math.sin(crest_angle),
        )
        cross = (flank[0] - root[0]) * (crest[1] - root[1]) - (flank[1] - root[1]) * (
            crest[0] - root[0]
        )
        assert cross == pytest.approx(0.0, abs=1e-9)


def test_registry_row_is_the_turned_brass_mha_126() -> None:
    row = _config.parts("pd-transgear-thumbnut")
    assert row["number"] == "MHA-PD-13"
    assert int(row["quantity"]) == 1
    assert "C36000" in row["material_specification"]
    assert row["tolerance_class"] == "machined_block"
    assert "fit_class" not in row


def _nut_fits_stud(nut, stud) -> bool:
    """The nut's tapped thread is the stud's: same size, same major, and the
    stud's thread blank is turned under that major."""
    return (
        nut.THREAD == stud.THREAD
        and nut.TAP_SPEC.size == stud.THREAD
        and nut.THREAD_MAJOR == pytest.approx(stud.THREAD_MAJOR)
        and stud.THREAD_BLANK_DIA <= nut.THREAD_MAJOR
    )


def test_the_nut_thread_is_the_knob_shaft_stud_thread() -> None:
    """R9-11: the nut runs on the MHA-PD-08 stud."""
    import pd_transgear_knob_shaft_spec as stud

    assert _nut_fits_stud(spec, stud)
    # Negative control: a #10-32 stud is refused.
    other = SimpleNamespace(
        THREAD="#10-32",
        THREAD_MAJOR=_hole_spec.THREAD_MAJOR_MM["#10-32"],
        THREAD_BLANK_DIA=_hole_spec.THREAD_MAJOR_MM["#10-32"],
    )
    assert not _nut_fits_stud(spec, other)


# Face view, run 20261001T151531763Z, as its layout audit measured them: the
# thread callout's leader, from its arrow on the tap drill to its knee, and
# the shoulder of SolidWorks' own tapped-hole note.  The note's drop
# to its arrow on the countersink is the 19e33c6c2 audit's (the same note,
# DetailItem348; the run's audit reported only the shoulder it crossed).
_THREAD_CALLOUT_LEADER = LeaderSegment(
    "hole-callout RD1", "note", 0.0873, 0.1723, 0.1014, 0.2166
)
_TAPPED_HOLE_NOTE_LEADER = (
    LeaderSegment("note DetailItem348", "note", 0.0977, 0.1866, 0.0913, 0.1866),
    LeaderSegment("note DetailItem348", "note", 0.0908, 0.1863, 0.0850, 0.1745),
)


def test_the_tapped_hole_note_whose_leader_the_callout_crossed_is_removed() -> None:
    """Run 20261001T151531763Z failed its layout audit on leader-crosses-leader
    at (91.9, 186.6) mm: the callout's leader through the auto-inserted note's
    shoulder.  The note restates the callout's thread, so finalize deletes it
    before the audit, as every sibling tapped-hole sheet does."""
    [crossing] = find_leader_leader_crossings(
        [_THREAD_CALLOUT_LEADER, *_TAPPED_HOLE_NOTE_LEADER]
    )
    assert {crossing.a.label, crossing.b.label} == {
        "hole-callout RD1",
        "note DetailItem348",
    }
    assert (crossing.x, crossing.y) == pytest.approx((0.0919, 0.1866), abs=1e-4)


def test_the_knurl_is_the_designated_wheel() -> None:
    """R9-57: the modelled teeth are the 90° straight knurl the callout names
    (25 TPI, 1.016 mm pitch), so the shop's wheel forms what the model shows."""
    assert spec.KNURL_PITCH == pytest.approx(25.4 / 25)
    assert spec.KNURL_CREST_PITCH == pytest.approx(spec.KNURL_PITCH, rel=0.01)
    assert spec.KNURL_TOOTH_ANGLE_DEG == pytest.approx(90.0, abs=2.0)
    assert spec.KNURL_DESIGNATION in spec.KNURL_CALLOUT
    # Negative control: the 19e33c6c2 model (60 teeth over a Ø19.7 root
    # under its Ø20.5 crests) was a 1.07-pitch, 108.5° V no standard wheel forms.
    old_angle = spec.knurl_tooth_angle_deg(20.5, 19.7, 60)
    assert old_angle == pytest.approx(108.5, abs=0.1)
    assert math.pi * 20.5 / 60 - spec.KNURL_PITCH > 0.01


def test_the_knurl_designation_is_authored_where_it_prints() -> None:
    """Run 20261001T154021634Z's machinist review: the sheet showed Ø20.5 and
    no knurl.  The designation rode a two-line above-callout, which SolidWorks
    stored but did not print; one line in that compartment prints.  Round 3:
    a callout wider than the Ø.81 span ran the dimension line out under its
    text, so it fits between the extension lines."""
    from _layout_geometry import estimate_text_box

    above = drawing.DIMENSION_CALLOUTS_ABOVE
    assert spec.KNURL_DESIGNATION in above["HeadDia"]
    assert "OVER KNURL" in drawing.DIMENSION_SUFFIXES["HeadDia"]
    assert drawing._printable_above_callouts(above) == above
    with pytest.raises(RuntimeError, match="HeadDia"):
        drawing._printable_above_callouts(
            {"HeadDia": f"STRAIGHT KNURL {spec.KNURL_DESIGNATION}\nDIA OVER KNURL"}
        )

    def width(text: str) -> float:
        box = estimate_text_box(text, anchor=(0.0, 0.0), height=0.0035, reference=5)
        assert box is not None
        return box.xmax - box.xmin

    # The estimate reads ~11 % short of the printed ink (round 3's callout:
    # 0.104 estimated, 0.116 printed), so charge that margin.
    span = spec.HEAD_DIA * drawing._S / 1000.0
    assert 1.15 * width(above["HeadDia"]) < span
    # Negative control: round 3's one-line callout overran the span.
    assert width("STRAIGHT KNURL 25 TPI, 90° TOOTH; DIA OVER KNURL") > span


def test_the_shortest_nut_keeps_full_thread_for_the_stud() -> None:
    """The overall length prints at .XX; the shortest nut it admits still
    gives the stud 1.5D of the nut's full thread."""
    import pd_transgear_drive_collar_spec as collar
    import pd_transgear_knob_shaft_spec as stud

    assert spec.OVERALL_LENGTH_LO == pytest.approx(-0.254)
    assert collar.NUT_LENGTH_MIN == pytest.approx(13.716)
    assert collar.THUMBNUT_ENGAGEMENT_WORST >= 1.5 * stud.THREAD_MAJOR
    # The nut's own full thread over its shortest length, the front
    # countersink on the deepest printed floor.
    shortest_rim = spec.RIM_Y + spec.OVERALL_LENGTH_LO
    full = shortest_rim - spec.FRONT_THREAD_LOSS - spec.REAR_FULL_THREAD_Y
    assert full >= 1.5 * spec.THREAD_MAJOR


def _section_station(x: float) -> float:
    """Model station (from the seat face) of sheet ``x`` on A-A (seat right)."""
    return spec.OVERALL_LENGTH / 2.0 - (x - drawing.SECTION_CENTER[0]) * 1000.0 / drawing._S


def test_the_section_lies_axis_horizontal_beside_the_face_view() -> None:
    """Round 4 of run 20261107T201806645Z (rule 11): A-A stood axis-vertical.
    It lies as in the lathe, rim left and seat right, on the face view's
    horizontal centreline (third angle), cut on the face view's vertical
    centreline."""
    assert drawing.SECTION_CENTER[1] == drawing.FACE_CENTER[1]
    assert drawing.FACE_VIEW_ANGLE == pytest.approx(math.pi / 2.0)
    (x0, y0), (x1, y1) = drawing.SECTION_LINE
    assert x0 == x1 == drawing.FACE_CENTER[0]
    assert y1 - y0 > 2.0 * drawing.HALF_HEAD
    assert drawing.RIM_X < drawing.SEAT_X
    assert drawing.SEAT_X - drawing.RIM_X == pytest.approx(
        spec.OVERALL_LENGTH * drawing._S / 1000.0
    )
    assert _section_station(drawing.SEAT_X) == pytest.approx(0.0)
    assert drawing.FACE_CENTER[0] + drawing.HALF_HEAD < drawing.SECTION_KEEP["HeadDia"][0]
    # The isometric stays right of everything A-A prints.
    assert max(x for x, _ in drawing.SECTION_KEEP.values()) + 0.035 < drawing.ISO_CENTER[0] - 0.035


def test_the_neck_diameters_print_across_their_own_stations() -> None:
    """Owner ruling 2026-11-29 (#3902, operation video 2:07/3:35): the neck
    is one concave arc.  The seat Ø's line crosses the neck just inside the
    seat face, past the rear countersink's cone and short of the waist, so its
    extension lines run in the neck's hollow; the waist Ø's crosses at the
    waist; both texts stand below the part, the waist's below the seat's."""
    seat_x, seat_y = drawing.SECTION_KEEP["SeatDia"]
    waist_x, waist_y = drawing.SECTION_KEEP["WaistDia"]
    assert _section_station(waist_x) == pytest.approx(spec.WAIST_Y)
    station = _section_station(seat_x)
    assert spec.REAR_CSK_APEX_Y - spec.TAP_DRILL_DIA / 2.0 < station < spec.WAIST_Y / 2.0
    # The arc stands inside the seat Ø along the seat Ø's extension lines.
    cx, cy = spec.NECK_CENTRE
    arc_r = cx - math.sqrt(spec.NECK_RADIUS**2 - (station - cy) ** 2)
    assert arc_r < spec.SEAT_DIA / 2.0 - 0.5
    assert seat_y < drawing._section_y(-spec.SEAT_DIA / 2.0) - 0.008
    assert waist_y < seat_y - 0.008
    # Each text clears the other's dimension line.
    from _layout_geometry import estimate_text_box

    def box(text: str, anchor: tuple[float, float]):
        found = estimate_text_box(text, anchor=anchor, height=0.0035, reference=2)
        assert found is not None
        return found

    assert box("Ø.55", (seat_x, seat_y)).xmin > waist_x + 0.002
    assert box("Ø.40", (waist_x, waist_y)).xmax < drawing.SEAT_X
    # The cone diameter's line stands right of the seat face, its two rows
    # below the seat's value and the waist's and above the caption; the seat
    # value's text ends short of it.
    dia = drawing.SECTION_KEEP["CountersinkDia"]
    assert drawing.SEAT_X < dia[0] < drawing.SEAT_X + 0.012
    assert dia[1] < waist_y - 0.008
    assert box("Ø.55", (seat_x, seat_y)).xmax < dia[0] - 0.003
    turned = set().union(
        *(spec.DRAWING_DIMENSIONS[feature] for feature in ("HeadProfile", "NeckProfile", "DishProfile"))
    )
    assert len(turned) == 9


def test_the_neck_radius_prints_as_a_reference_in_the_hollow() -> None:
    """The arc's radius is fixed by the seat Ø, the waist Ø and the neck's
    length: the model drives it (a driven dimension), the sheet prints it in
    parentheses, its text inside the arc's circle above the neck, clear of
    the seat face's extension line, the head's rear face and the neck."""
    assert spec.DRAWING_DIMENSIONS["NeckProfile"] == {"SeatDia", "WaistDia", "NeckRadius"}
    assert drawing.DIMENSION_PREFIXES["NeckRadius"] == "(R" == spec.NECK_RADIUS_PREFIX
    assert drawing.DIMENSION_SUFFIXES["NeckRadius"] == ")" == spec.NECK_RADIUS_SUFFIX
    # The R.219 form: 7/32 in, a radius-gauge leaf.
    assert spec.NECK_RADIUS / 25.4 == pytest.approx(7.0 / 32.0, abs=5e-4)
    from _layout_geometry import estimate_text_box

    x, y = drawing.SECTION_KEEP["NeckRadius"]
    cx, cy = spec.NECK_CENTRE
    station = _section_station(x)
    radius = (y - drawing.SECTION_CENTER[1]) * 1000.0 / drawing._S
    assert math.hypot(radius - cx, station - cy) < spec.NECK_RADIUS - 1.0
    text = estimate_text_box("(R.22)", anchor=(x, y), height=0.0035, reference=2)
    assert text is not None
    assert text.xmax < drawing.SEAT_X - 0.002
    assert text.xmin > drawing._section_x(spec.HEAD_REAR_Y) + 0.002
    assert text.ymin > drawing._section_y(spec.SEAT_DIA / 2.0) + 0.001
    assert text.ymax < drawing.HEAD_TOP
    # Its leader meets the arc on the seat's side of the waist Ø's arrow.
    assert station < spec.WAIST_Y


def test_the_waist_wall_is_stated_once_on_the_sheet() -> None:
    """Rule 20: the Ø.40 waist over the 1/4-20 tap (owner ruling 2026-11-29
    (#3902) 1/4-20 stud) leaves the wall under the .080 target and over the
    .060 floor; the sheet states it as a plain fact, floored to three places,
    and nothing argues for it."""
    assert drawing.DRAWING_NOTES == spec.WAIST_WALL_NOTE == "WALL AT WAIST .069 MIN"
    assert spec.WALL_FLOOR_MM <= spec.WAIST_WALL_WORST < spec.WALL_TARGET_MM
    assert spec.WAIST_WALL_STATED_MIN * 25.4 <= spec.WAIST_WALL_WORST
    for word in ("EXCEPTION", "ACCEPTED", "RULING", "POLICY", "RULE"):
        assert word not in drawing.DRAWING_NOTES
    neck = drawing._FEATURE_REQUIREMENTS["step_neck"]
    assert neck.fields["wall_min"][0] == spec.WAIST_WALL_WORST
    assert neck.fields["dia"][0] == pytest.approx(
        [spec.WAIST_DIA - 0.254, spec.WAIST_DIA + 0.254]
    )
    assert neck.fields["radius_ref"][0] == spec.NECK_RADIUS
    # The note stands inside the left border, under the face view.
    assert drawing.NOTES_XY[0] > SHEET_INNER_LEFT
    assert drawing.NOTES_XY[1] < drawing.FACE_CENTER[1] - drawing.HALF_HEAD


def test_the_neck_volume_is_the_revolved_arc() -> None:
    """The volume check's neck is the arc revolved exactly: the analytic
    integral agrees with a midpoint sum of pi r(y)^2, and the arc meets the
    seat Ø on the seat face and the neck top's Ø under the head."""
    cx, cy = spec.NECK_CENTRE
    radius = spec.NECK_RADIUS

    def r(y: float) -> float:
        return cx - math.sqrt(radius**2 - (y - cy) ** 2)

    assert r(0.0) == pytest.approx(spec.SEAT_DIA / 2.0)
    assert r(spec.HEAD_REAR_Y) == pytest.approx(spec.NECK_TOP_DIA / 2.0)
    assert r(spec.WAIST_Y) == pytest.approx(spec.WAIST_DIA / 2.0)
    steps = 20000
    h = spec.HEAD_REAR_Y / steps
    summed = sum(math.pi * r((k + 0.5) * h) ** 2 * h for k in range(steps))
    assert part.V_NECK == pytest.approx(summed, rel=1e-7)
    # Negative control: the neck's Ø.55 x .33 turned blank, before the form
    # tool, is not the neck.
    blank = math.pi * (spec.SEAT_DIA / 2.0) ** 2 * spec.HEAD_REAR_Y
    assert part.V_NECK < blank - 100.0


def test_lengths_read_from_the_seat_face() -> None:
    """Machinist review: lengths chained off the head's shoulder.  The head's
    rear face reads from the faced seat face, baseline with the overall
    length; the neck runs between them and prints no length of its own."""
    assert spec.DRAWING_DIMENSIONS["HeadProfile"] == {"HeadDia", "HeadRearY", "OverallLength"}
    assert spec.HEAD_REAR_Y == pytest.approx(8.382)
    # Two lanes above the knurl, the head's rear face inner, overall outer,
    # each text mid-span from the seat and its line on its lane.
    lines = []
    for name, end, lane in zip(
        ("HeadRearY", "OverallLength"),
        (spec.HEAD_REAR_Y, spec.OVERALL_LENGTH),
        drawing.LENGTH_LANES,
        strict=True,
    ):
        x, y = drawing.SECTION_KEEP[name]
        assert _section_station(x) == pytest.approx(end / 2.0), name
        line = y - drawing.DIM_LINE_BELOW_TEXT
        assert line == pytest.approx(drawing.HEAD_TOP + lane), name
        lines.append(line)
    assert all(b - a >= 0.009 for a, b in zip(lines, lines[1:]))
    assert lines[0] - drawing.HEAD_TOP >= 0.008
    # Run 20261024T025840809Z: an outside arrow hung past the seat into
    # the cone diameter's "max."; the head's rear face holds its arrows
    # inside, and round 3's knurl diameter, whose outside tail ran under its
    # callout.
    assert drawing.ARROWS_INSIDE == ("HeadRearY", "HeadDia")


def test_the_section_axis_is_sketched_at_the_sheet_scale() -> None:
    """Round 3's gating finding: the projected axis passed straight into the
    3:1 sheet sketch printed three times out, from the top border down onto
    the isometric.  Sketch points are sheet points over the sheet scale, so
    the printed line lands back on the section."""
    end = (
        drawing._section_x(-drawing.AXIS_OVERSHOOT_MM),
        drawing.SECTION_CENTER[1],
    )
    sketch = drawing._sheet_sketch_point(end)
    printed = (sketch[0] * drawing._S, sketch[1] * drawing._S)
    assert printed == pytest.approx(end)
    # Negative control: the unscaled point prints off the 431.8 mm sheet.
    assert end[0] * drawing._S > 0.4318


def test_the_waist_stays_inside_the_neck_at_every_printed_corner(monkeypatch) -> None:
    """At the printed worst case the waist's largest Ø stays under the seat's
    smallest, and the head's rear face at its lowest stays off the seat face,
    so the neck keeps its hollow."""
    band = printed_band_mm(2, unit=spec.UNIT)
    assert spec.WAIST_UNDER_SEAT_WORST == pytest.approx(
        ((spec.SEAT_DIA - band) - (spec.WAIST_DIA + band)) / 2.0
    )
    assert spec.WAIST_UNDER_SEAT_WORST == pytest.approx(1.651)
    # The spec's own gate refuses a head rear face whose printed row reaches
    # the seat face (its low band alone widened; the walls read its high).
    import _printed_tolerance

    real = _printed_tolerance.printed_deviations

    def reaching(nominal: float, places: int, **kwargs) -> tuple[float, float]:
        lo, hi = real(nominal, places, **kwargs)
        return (-nominal, hi) if nominal == spec.HEAD_REAR_Y else (lo, hi)

    with pytest.raises(AssertionError, match="neck has no waist"):
        _thumbnut_spec_with(monkeypatch, _printed_tolerance, "printed_deviations", reaching)


def test_the_section_caption_hangs_below_the_cone_diameter() -> None:
    """Machinist review: the cone diameter's line and extension lines struck the
    default caption's letters.  The caption's top stands below the cone
    diameter's two rows (value and BOTH ENDS) and the dish depth."""
    from _layout_geometry import estimate_text_box

    caption = drawing.SECTION_CAPTION_XY
    assert caption[0] == drawing.SECTION_CENTER[0]
    cone = estimate_text_box(
        "Ø.27 MAX X 90°\nBOTH ENDS",
        anchor=drawing.SECTION_KEEP["CountersinkDia"],
        height=0.0035,
        reference=2,
    )
    assert cone is not None
    assert cone.ymin - caption[1] >= 0.004
    assert drawing.SECTION_KEEP["DishDepth"][1] - caption[1] >= 0.010
    # The caption (one row now that it states no scale) stays above the
    # inner border, 12.7 mm up.
    assert caption[1] - 0.008 > 0.0127 + 0.005


def test_dimension_affixes_are_written_and_read_back(monkeypatch) -> None:
    class Display:
        def __init__(self):
            self.text = {1: "", 2: ""}

        def SetText(self, part, text):
            self.text[part] = text

        def GetText(self, part):
            return self.text[part]

    annotations = {
        name: SimpleNamespace(name=name, display=Display())
        for name in ("HeadDia", "CountersinkDia", "NeckRadius")
    }
    for annotation in annotations.values():
        annotation.GetSpecificAnnotation = lambda a=annotation: a.display
    monkeypatch.setattr(drawing, "_early_bound", lambda value, _kind: value)
    monkeypatch.setattr(drawing, "dimension_name", lambda _adapter, item: item.name)
    drawing._set_dimension_affixes(object(), list(annotations.values()))
    cone = annotations["CountersinkDia"].display.text
    assert cone == {1: "<HOLE-SINK><MOD-DIAM>", 2: " MAX X 90°"}
    assert annotations["NeckRadius"].display.text == {1: "(R", 2: ")"}
    with pytest.raises(RuntimeError, match="no thumbnut dimension"):
        drawing._set_dimension_affixes(object(), [annotations["HeadDia"]])


def test_the_thread_callout_stays_inside_the_left_border() -> None:
    """The source 1/4-20 thread fits; a deliberate border-crossing anchor fails."""
    from _layout_geometry import estimate_text_box

    text = f"{spec.THREAD} UNC - 2B THRU ALL"

    def left_edge(anchor: tuple[float, float]) -> float:
        box = estimate_text_box(text, anchor=anchor, height=0.0035, reference=5)
        assert box is not None
        return box.xmin

    assert left_edge(drawing.THREAD_CALLOUT_XY) > SHEET_INNER_LEFT + 0.003
    # Negative control: place the centre directly on the border.
    old = (SHEET_INNER_LEFT, drawing.THREAD_CALLOUT_XY[1])
    assert left_edge(old) < SHEET_INNER_LEFT


def test_build_pins_the_sheet_before_the_section_and_writes_affixes_after_callouts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    source = tmp_path / "source.SLDPRT"
    source.write_bytes(b"")
    monkeypatch.setattr(drawing, "SOURCE", source)
    seat = stub_seat(monkeypatch, drawing)
    monkeypatch.setattr(drawing, "_assert_native_thread", MagicMock())
    seat.new_project_drawing.return_value = (MagicMock(), MagicMock())
    seat.curate_view_dimensions.side_effect = (
        lambda _adapter, _view, *, view_label, **_kwargs: [f"{view_label} dimension"]
    )
    drawing.build(offline_adapter())

    (written,) = seat._set_dimension_affixes.call_args_list
    assert written.args[1] == ["axial section dimension"]
    names = [name for name, _args, _kwargs in seat.mock_calls]
    assert names.index("_pin_sheet_scale") < names.index("create_section_view")
    affixes = names.index("_set_dimension_affixes")
    callouts = [k for k, name in enumerate(names) if name == "set_dimension_callouts"]
    assert len(callouts) == 2 and max(callouts) < affixes < names.index("finalize_drawing")
    # Rule 20: the waist's wall note, once.
    (note,) = seat.add_note.call_args_list
    assert note.args[1:] == (drawing.DRAWING_NOTES, *drawing.NOTES_XY)

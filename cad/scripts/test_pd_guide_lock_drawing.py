"""Offline contracts for the guide-lock drawing."""

from __future__ import annotations

from pathlib import Path

import pytest

import build_pd_guide_lock as lock
import draw_pd_guide_lock as drawing
import pd_guide_lock_spec
from _drawing_registry import DRAWINGS_BY_NAME
from _hole_spec import blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import drilled_oversize_mm, printed_band_mm


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-guide-lock.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-guide-lock.pdf")
    assert drawing.PNG.as_posix().endswith("/png/pd-guide-lock_drawing.png")
    assert DRAWINGS_BY_NAME["pd_guide_lock"].script == Path(drawing.__file__).resolve()


def test_spec_is_the_single_source_of_the_marked_dimension_set() -> None:
    # The drift alarm: the part-side mark set and the drawing-side keep set are
    # BOTH the shared spec's map, and the drawing's view math reads the spec's
    # nominal spans, not a divergent copy.
    assert lock.DRAWING_DIMENSIONS is pd_guide_lock_spec.DRAWING_DIMENSIONS
    marked = set().union(*pd_guide_lock_spec.DRAWING_DIMENSIONS.values())
    kept = set(drawing.FRONT_KEEP) | set(drawing.RIGHT_KEEP)
    assert kept == marked
    assert (drawing.LOCK_WIDTH, drawing.LOCK_HEIGHT) == (
        pd_guide_lock_spec.LOCK_WIDTH,
        pd_guide_lock_spec.LOCK_HEIGHT,
    )
    assert lock.HOLE_XY is pd_guide_lock_spec.HOLE_XY


def test_hole_contract_is_part_owned_and_resolved() -> None:
    spec = pd_guide_lock_spec.HOLE_SPEC
    assert lock.HOLE_SPEC is spec
    assert drawing.HOLE_SPEC is spec
    # R9-49: the fractional 1/8 drill, transferred from the guide's taps,
    # carries the transfer's error over the screw majors
    # (pd_vn_guide_lock_screw_spec.LOCK_SET_OFFSET).
    assert spec.kind == "drilled_fractional"
    assert spec.size == "1/8"
    assert lock.HOLE_DIA == blind_cut_dia_mm(spec)
    assert drawing.HOLE_R_SHEET == (
        blind_cut_dia_mm(spec) * drawing.SHEET_SCALE[0] / 2000.0
    )


def test_sheet_runs_at_4_to_1_with_2_to_1_isometric() -> None:
    assert drawing.SHEET_SCALE == (4.0, 1.0)
    assert pd_guide_lock_spec.ISOMETRIC_VIEW_NOTE == "ISOMETRIC VIEW SCALE 2:1"


# Inch title block: .XX ±.01, .XXX ±.005; drilled holes +.004/-0. The
# transferred holes print plain at .XXX, so each stands up to its band from
# its drawn place relative to the plate's edges.
_TWO_PLACES = printed_band_mm(2, unit="in")
_DRILLED_PLUS = drilled_oversize_mm(unit="in")
_HOLE_BAND = printed_band_mm(3, unit="in")
_CHAR_WIDTH = 0.00276  # sheet m per character of 3.5-mm note text


def _ligaments(
    hole_y: float, width: float = pd_guide_lock_spec.LOCK_WIDTH
) -> dict[str, float]:
    r_max = (0.125 * 25.4 + _DRILLED_PLUS) / 2.0
    xs = [x for x, _ in pd_guide_lock_spec.HOLE_XY]
    height_min = pd_guide_lock_spec.LOCK_HEIGHT - _TWO_PLACES
    return {
        "guide-side edge": hole_y - _HOLE_BAND - r_max,
        "far edge": height_min - hole_y - _HOLE_BAND - r_max,
        "left edge": min(xs) - _HOLE_BAND - r_max,
        "right edge": (width - _TWO_PLACES) - max(xs) - _HOLE_BAND - r_max,
    }


def test_screw_holes_reach_the_wall_target_at_the_printed_worst_case() -> None:
    """Review of 19e33c6c2 (blocker): 2.5 from the guide-side edge left 0.81
    of ligament under the largest drilled 1/8 hole.  Machinist review ENFORCE
    (PR #1897): the 1.0 lip and the 22.0 plate left 1.83 and 1.53, under the
    2.0 target, so the plate laps the rail (holes on the .29 rail's tap row,
    .155 from that edge) and runs .89 long with the holes .157 and .709 from
    its left end; the inch print holds the .080 target (#290)."""
    assert min(_ligaments(2.5).values()) < 1.0
    assert min(_ligaments(3.5, width=22.0).values()) < WALL_TARGET_MM
    (hole_y,) = {y for _, y in pd_guide_lock_spec.HOLE_XY}
    assert hole_y == pytest.approx(0.155 * 25.4)
    assert [x for x, _ in pd_guide_lock_spec.HOLE_XY] == pytest.approx(
        [0.157 * 25.4, 0.709 * 25.4]
    )
    worst = _ligaments(hole_y)
    assert min(worst.values()) >= WALL_TARGET_MM
    assert pd_guide_lock_spec.HOLE_LIGAMENTS_WORST == pytest.approx(worst)
    # Finished (Codjiflo, #2124): both .010 breaks off each ligament leave the
    # guide-side wall at .0655 (the transferred holes at the .XXX ±.005
    # placement band), between the floor and the target (RV-01).
    assert pd_guide_lock_spec.HOLE_PLACEMENT_BAND == pytest.approx(0.005 * 25.4)
    finished = pd_guide_lock_spec.HOLE_LIGAMENTS_FINISHED
    assert finished == pytest.approx({k: v - 0.020 * 25.4 for k, v in worst.items()})
    assert min(finished.values()) == pytest.approx(0.0655 * 25.4, abs=1e-3)
    assert finished["left edge"] == pytest.approx(0.0675 * 25.4, abs=1e-3)
    assert pd_guide_lock_spec.HOLE_WALL_TEXT == "WALL .065 MIN TO EDGES"
    assert pd_guide_lock_spec.HOLE_PATTERN_X == pytest.approx(0.433 * 25.4)
    assert pd_guide_lock_spec.DRAWING_PRECISION_BY_NAME["Height"] == 2
    assert pd_guide_lock_spec.DRAWING_PRECISION_BY_NAME["Width"] == 2


def test_hole_coordinates_print_from_the_corner_without_a_frame() -> None:
    """drawing-guidelines.md rule 5 (avoid excessive GD&T): no frame on this
    plate; each hole coordinate prints from the plate's corner, plain at the
    title block's .XXX, and the shared Y once, 2X. Round-2 review: TRANSFER
    FROM MHA-PD-11 sets the positions, so a ±.001 band on them would be a
    second controlling value; the part carries none."""

    holes = pd_guide_lock_spec.DRAWING_DIMENSIONS["ScrewHoles"]
    assert holes == {"Hole1X", "Hole2X", "Hole1Y"} <= set(drawing.FRONT_KEEP)
    assert {pd_guide_lock_spec.DRAWING_PRECISION_BY_NAME[name] for name in holes} == {3}
    assert drawing.DIMENSION_PREFIXES["Hole1Y"] == "2X "
    assert len({y for _, y in pd_guide_lock_spec.HOLE_XY}) == 1


def test_the_drill_callout_stands_between_the_plate_and_the_right_view() -> None:
    text = f"2X Ø.125 {drawing.HOLE_EXTENT_TEXT}"
    half = len(text) * _CHAR_WIDTH / 2.0
    left, right = (
        drawing.HOLE_CALLOUT_XY[0] - half,
        drawing.HOLE_CALLOUT_XY[0] + half,
    )
    right_view_left = (
        drawing.RIGHT_CENTER[0]
        - pd_guide_lock_spec.LOCK_THICK * drawing.SHEET_SCALE[0] / 2000.0
    )
    assert drawing.RIGHT_EDGE_X < left and right < right_view_left


def test_the_drill_callout_prints_size_then_process_then_its_two_rows() -> None:
    """Rule 26: size, then process, then depth.  Rule 7: two rows of words,
    the route that sets the plain .XXX pattern (transferred from the mate's
    taps at assembly; the mate named once, on the pattern callout) and the
    finished wall to the edges (Codjiflo, #2124: both .010 breaks charged,
    RV-01)."""
    import _config

    rows = drawing.HOLE_CALLOUT_BELOW.split("\n")
    assert rows == [
        f"TRANSFER FROM {_config.parts('pd-platen-guide')['number']}",
        "WALL .065 MIN TO EDGES",
    ]
    # Each row is no wider than the native row the plate and right view
    # already bound (test above).
    assert max(len(row) for row in rows) <= len("2X Ø .125 DRILL THRU ALL")
    native = {5: "2X <MOD-DIAM><hw-diam> <hw-thru>", 6: "", 7: "", 8: ""}
    updated = drawing.hole_callout_definitions(native)
    assert updated[5] == "2X <MOD-DIAM><hw-diam> DRILL THRU"
    assert updated[8] == drawing.HOLE_CALLOUT_BELOW
    with pytest.raises(RuntimeError):
        drawing.hole_callout_definitions({**native, 5: "2X <MOD-DIAM><hw-diam>"})


def test_the_hole_coordinates_carry_their_value_only() -> None:
    """Rule 7: a location dimension carries its value (at the title block's
    band) and nothing else; the pattern callout names the mate once."""
    assert not hasattr(drawing, "DIMENSION_CALLOUTS_BELOW")
    assert set(drawing.DIMENSION_CALLOUTS) == {"Depth"}


# A three-row block (value plus the two-row mate callout) centres on its text
# position; its first row's top stands ~7.3 mm above it and the dimension's
# shelf hangs ~8.3 mm below (layout audit of farm run 20261024T123122680Z).
_BLOCK_TOP = 0.0073
_BLOCK_SHELF = 0.0083


def test_the_edge_coordinate_blocks_clear_each_other_and_the_18_000() -> None:
    """Machinist review r1-r3 of bef0d46b6: at the one-row positions the
    hole Y's line ran down through the 4.000's text and the 4.000's shelf
    fell onto the 18.000's dimension line."""
    y_x, y_y = drawing.FRONT_KEEP["Hole1Y"]
    x_x, x_y = drawing.FRONT_KEEP["Hole1X"]
    # The hole Y's line (at its text x) passes left of the whole 4.000 block.
    assert x_x - len(".157") * _CHAR_WIDTH / 2.0 > y_x
    # The 4.000's shelf, its dimension line, stands clear above the 18.000's
    # (the smaller dimension nearer the part); both three-row blocks hang
    # their shelves the same _BLOCK_SHELF below their text positions.
    assert x_y > drawing.FRONT_KEEP["Hole2X"][1] + 0.004
    # All three blocks stay under the Height's bottom arrow and the plate.
    for y in (y_y, x_y, drawing.FRONT_KEEP["Hole2X"][1]):
        assert y + _BLOCK_TOP < drawing.BOTTOM_EDGE_Y - 0.002


def test_the_18_000_block_stands_between_the_hole_extension_lines() -> None:
    """Machinist review at eecbf880d: the 18.000 now carries the mate block.
    Its shelf keeps the one-row line's place above the 22.5's text, and the
    block stands between hole 1's extension line (where the 4.000's line
    ends) and hole 2's."""
    x, y = drawing.FRONT_KEEP["Hole2X"]
    half = len(".709") * _CHAR_WIDTH / 2.0
    assert x - half > drawing._sheet_x(pd_guide_lock_spec.HOLE_XY[0][0]) + 0.002
    assert x + half < drawing.HOLE_2_X_SHEET - 0.002
    assert y - _BLOCK_SHELF > drawing.FRONT_KEEP["Width"][1] + 0.003


def test_the_thickness_value_stands_outboard_of_its_extension_lines() -> None:
    """Machinist review ENFORCE r1-r3: centred between the 1/16 sheet's
    extension lines, the value's digits sat on them; it stands right of the
    edge-on view, left of the isometric. The stock thickness prints REF with
    no band: the supplier's band governs it unprinted."""
    assert drawing.THICKNESS_SUFFIX == ") REF"
    printed = f"{drawing.THICKNESS_PREFIX}.0625{drawing.THICKNESS_SUFFIX}"
    x, _ = drawing.RIGHT_KEEP["Depth"]
    half = len(printed) * _CHAR_WIDTH / 2.0
    right_view_right = (
        drawing.RIGHT_CENTER[0]
        + pd_guide_lock_spec.LOCK_THICK * drawing.SHEET_SCALE[0] / 2000.0
    )
    assert x - half > right_view_right + 0.002
    stock_half = len(pd_guide_lock_spec.LOCK_STOCK_CALLOUT) * _CHAR_WIDTH / 2.0
    assert x + stock_half < drawing.ISO_CENTER[0] - 0.015


def test_the_hole_y_text_stays_inside_the_border_and_under_the_plate() -> None:
    x, y = drawing.FRONT_KEEP["Hole1Y"]
    half = len("2X .155") * _CHAR_WIDTH / 2.0
    assert x - 2.0 * half > 0.0127  # right-aligned or centred, inside
    assert y < drawing.BOTTOM_EDGE_Y - 0.004
    assert x + half < drawing.LEFT_EDGE_X  # clear of Hole1X's extension


def test_the_hole_1_x_text_stands_outboard_of_its_extension_lines() -> None:
    """Machinist review of 40e51b9a7: between its extension lines the 4.000's
    text sat on hole 1's own extension line. It now stands left of the plate's
    left edge, right of the 2X hole Y's dimension line."""
    x, y = drawing.FRONT_KEEP["Hole1X"]
    half = len(".157") * _CHAR_WIDTH / 2.0
    assert x + half < drawing.LEFT_EDGE_X - 0.002
    assert y > drawing.FRONT_KEEP["Hole2X"][1] + 0.004


def test_the_height_text_sits_between_its_extension_lines() -> None:
    """Machinist review of 1c9f9b2a6: inboard of the hole Y dimension the
    height's value sat on the plate's top-edge extension line. It now stands
    mid-way between the top and bottom extension lines, left of the hole Y
    dimension line, where the hole Y extension stops, and carries no callout
    (Codex P1 on #1353: drawing-guidelines.md rule 7 (notes: few, flagged, never a method) bars a design-intent note)."""
    assert "Height" not in drawing.DIMENSION_CALLOUTS
    assert not hasattr(drawing, "HEIGHT_BAND_CALLOUT")
    x, y = drawing.FRONT_KEEP["Height"]
    half_w = len("9.6") * _CHAR_WIDTH / 2.0
    assert x - half_w > 0.0127
    assert x + half_w < drawing.FRONT_KEEP["Hole1Y"][0] - 0.002
    half_h = 0.0035 / 2.0
    assert y + half_h < drawing._sheet_y(pd_guide_lock_spec.LOCK_HEIGHT) - 0.005
    assert y - half_h > drawing.BOTTOM_EDGE_Y + 0.005


def test_the_views_sit_centred_between_the_border_and_title_block() -> None:
    """Machinist review of 40e51b9a7: the group sat low and left under an
    empty upper field. The dimension stack's bottom (Width) and the top
    (4X R, the stock callout) stand about equally off the title block's top
    and the border."""
    border_top, title_top = 0.279 - 0.0127, 0.065
    bottom = drawing.FRONT_KEEP["Width"][1]
    top = max(drawing.FRONT_KEEP["CornerR"][1], drawing.RIGHT_KEEP["Depth"][1] + 0.006)
    assert abs((bottom - title_top) - (border_top - top)) < 0.015
    assert drawing.RIGHT_CENTER[1] == drawing.FRONT_CENTER[1]


def test_the_four_rounded_corners_print_once_4x_clear_of_the_holes() -> None:
    """2026-10-11 (user): the plate's corners are rounded per the ch22 back
    photo; R 5/64 printed once 4X as the Haas leaves' R.0625-.0938 (delegated
    ruling 2026-12-21, R52 option B after the owner's 2026-12-20 ask to fit
    the Haas gauge, #4171/#2144), and the holes stay outside every corner's
    R x R square at the largest printed radius, so their edge ligaments still
    run to straight edges."""

    r = pd_guide_lock_spec.CORNER_R
    assert r == pytest.approx(5.0 / 64.0 * 25.4)
    low, high = pd_guide_lock_spec.CORNER_R_LIMITS
    assert (low / 25.4, high / 25.4) == pytest.approx((0.0625, 0.0938))
    assert pd_guide_lock_spec.DRAWING_DIMENSIONS["Corners"] == {"CornerR"}
    assert pd_guide_lock_spec.DRAWING_PRECISION_BY_NAME["CornerR"] == 4
    # A custom prefix replaces SolidWorks' own "R" (farm run
    # 20261012T061737079Z printed "4X 1.8"), so the prefix carries it.
    assert drawing.DIMENSION_PREFIXES["CornerR"] == "4X R"
    r_max = high
    x_min = min(x for x, _ in pd_guide_lock_spec.HOLE_XY) - _HOLE_BAND
    x_from_right = (
        pd_guide_lock_spec.LOCK_WIDTH
        - _TWO_PLACES
        - max(x for x, _ in pd_guide_lock_spec.HOLE_XY)
        - _HOLE_BAND
    )
    assert min(x_min, x_from_right) > r_max


def test_the_printed_radius_owns_the_top_right_arc_its_text_stands_off() -> None:
    """The printed fillet's only edge is the top-right corner, and the text
    lies up-right of that arc's centre (inside the arc's 0-90 deg sweep), so
    the leader runs from the arc straight out to the text over no geometry."""
    import math

    x, y = drawing.FRONT_KEEP["CornerR"]
    r_sheet = pd_guide_lock_spec.CORNER_R * drawing.SHEET_SCALE[0] / 1000.0
    cx = drawing.RIGHT_EDGE_X - r_sheet
    cy = drawing._sheet_y(pd_guide_lock_spec.LOCK_HEIGHT) - r_sheet
    angle = math.degrees(math.atan2(y - cy, x - cx))
    assert 15.0 < angle < 75.0


def test_the_corner_radius_stands_off_the_top_right_corner() -> None:
    """The 4X R text rides above and right of the plate: clear of the Height's
    extension lines (left), the drill callout below it, and the right view."""
    x, y = drawing.FRONT_KEEP["CornerR"]
    half = len("4X R.0938") * _CHAR_WIDTH / 2.0
    top_edge_y = drawing._sheet_y(pd_guide_lock_spec.LOCK_HEIGHT)
    assert y > top_edge_y + 0.010
    assert x - half > drawing.RIGHT_EDGE_X
    assert y > drawing.HOLE_CALLOUT_XY[1] + 0.015
    right_view_left = (
        drawing.RIGHT_CENTER[0]
        - pd_guide_lock_spec.LOCK_THICK * drawing.SHEET_SCALE[0] / 2000.0
    )
    assert x + half < right_view_left


def test_the_plate_is_1_16_sheet_under_its_own_mill_band() -> None:
    """2026-10-11 (user): the lock is 1/16 in sheet as supplied. The
    supplier's band governs the stock thickness, so it prints as its
    fraction, REF (#290), with the stock callout above it, and the registry
    names the stock and its band. Owner ruling 2026-12-19 (#4640): the band
    is +.005/-.006, so the bought McMaster 7702N136 strip (-.006/0) is
    inside it as supplied."""
    import _config

    assert pd_guide_lock_spec.LOCK_THICK == pytest.approx(25.4 / 16.0)
    assert pd_guide_lock_spec.LOCK_THICK_DEVIATIONS == pytest.approx(
        (0.005 * 25.4, -0.006 * 25.4)
    )
    assert drawing.DIMENSION_CALLOUTS == {
        "Depth": pd_guide_lock_spec.LOCK_STOCK_CALLOUT
    }
    assert "AS SUPPLIED" in pd_guide_lock_spec.LOCK_STOCK_CALLOUT
    # An above-callout with a line break never prints.
    assert "\n" not in pd_guide_lock_spec.LOCK_STOCK_CALLOUT
    spec = _config.parts("pd-guide-lock")
    assert pd_guide_lock_spec.LOCK_STOCK_SKU in spec["material_specification"]
    assert "+.005/-.006 in" in spec["material_specification"]
    assert "1/16" in spec["material"]
    # Machinist review ENFORCE (PR #1897, rule 2): the printed band, not a
    # grade or ground form, is the requirement, so the field names the family.
    assert spec["material"].startswith("LOW-CARBON STEEL")
    assert "GROUND" not in spec["material"].upper()


def test_part_registry_row_carries_the_title_block_facts() -> None:
    """Stock, finish and quantity live in the title block, not in notes."""
    import _config

    spec = _config.parts("pd-guide-lock")
    assert spec["material_specification"]
    assert "black oxide" in str(spec["finish"]).lower()
    assert int(spec["quantity"]) == 4


def test_in_line_holes_meet_at_the_row_midpoint_centerline() -> None:
    """Rule 26 (standard forms only): the two in-line Ø .125 holes share a
    continuous horizontal centerline connecting both axes across the 2X .155
    row, meeting cleanly at the hole pattern's midpoint."""
    r_mm = blind_cut_dia_mm(pd_guide_lock_spec.HOLE_SPEC) / 2.0
    x1, x2 = (x for x, _ in pd_guide_lock_spec.HOLE_XY)
    assert drawing.HOLE_ROW_INNER_EXT_MM > 0.0
    left_tip = x1 + r_mm + drawing.CENTRE_MARK_LINE_BASE_MM + drawing.HOLE_ROW_INNER_EXT_MM
    right_tip = x2 - r_mm - drawing.CENTRE_MARK_LINE_BASE_MM - drawing.HOLE_ROW_INNER_EXT_MM
    assert left_tip == pytest.approx(pd_guide_lock_spec.HOLE_PATTERN_X)
    assert right_tip == pytest.approx(pd_guide_lock_spec.HOLE_PATTERN_X)
    assert drawing.HOLE_1_X_SHEET == pytest.approx(drawing._sheet_x(x1))


def test_connect_hole_row_centerline_extends_inner_arms_regardless_of_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Extend left hole's Right handle and right hole's Left handle even when
    SolidWorks returns center marks right-to-left, guarding against duplicate
    auto_center_marks and verifying readback."""
    rebuilt: list[str] = []
    monkeypatch.setattr(drawing, "_early_bound", lambda obj, _iface: obj)
    monkeypatch.setattr(
        drawing, "rebuild_drawing", lambda _adapter, *, label: rebuilt.append(label)
    )

    class _FakeAnnotation:
        def __init__(self, pos: tuple[float, float, float]) -> None:
            self._pos = pos

        def GetPosition(self) -> tuple[float, float, float]:
            return self._pos

    class _FakeCenterMark:
        def __init__(
            self, pos: tuple[float, float, float], nxt: _FakeCenterMark | None = None
        ) -> None:
            self._ann = _FakeAnnotation(pos)
            self._next = nxt
            self.UseDocDisplaySettings = True
            self.ShowLines = False
            self.extended: dict[int, float] = {}

        def GetAnnotation(self) -> _FakeAnnotation:
            return self._ann

        def GetNext(self) -> _FakeCenterMark | None:
            return self._next

        def SetExtendedLength(self, group_id: int, handle: int, length: float) -> bool:
            assert group_id == 0
            self.extended[handle] = length
            return True

        def GetExtendedLength(self, group_id: int, handle: int) -> float:
            assert group_id == 0
            return self.extended.get(handle, 0.0)

    class _FakeView:
        def __init__(self, first: _FakeCenterMark | None) -> None:
            self._first = first

        def GetFirstCenterMark2(self) -> _FakeCenterMark | None:
            return self._first

    # Reverse order (right hole first, matching SolidWorks COM order in layout audit).
    left_mark = _FakeCenterMark((drawing.HOLE_1_X_SHEET - 0.003, drawing.HOLE_Y_SHEET - 0.005, 0.0))
    right_mark = _FakeCenterMark(
        (drawing.HOLE_2_X_SHEET - 0.004, drawing.HOLE_Y_SHEET - 0.004, 0.0),
        nxt=left_mark,
    )
    drawing._connect_hole_row_centerline(object(), _FakeView(right_mark))

    expected_m = drawing.HOLE_ROW_INNER_EXT_MM / 1000.0
    assert left_mark.UseDocDisplaySettings is False
    assert left_mark.ShowLines is True
    assert left_mark.extended == {drawing._CENTER_MARK_HANDLE_RIGHT: pytest.approx(expected_m)}
    assert right_mark.UseDocDisplaySettings is False
    assert right_mark.ShowLines is True
    assert right_mark.extended == {drawing._CENTER_MARK_HANDLE_LEFT: pytest.approx(expected_m)}
    assert rebuilt == ["guide-lock hole-row centreline"]

    # Wrong center-mark count fails loud instead of silently leaving disconnected marks.
    with pytest.raises(RuntimeError, match="expected 2 screw-hole centre marks"):
        drawing._connect_hole_row_centerline(object(), _FakeView(left_mark))

    # Mismatched hole position fails loud.
    bad_left = _FakeCenterMark((0.050, drawing.HOLE_Y_SHEET, 0.0))
    bad_right = _FakeCenterMark(
        (drawing.HOLE_2_X_SHEET, drawing.HOLE_Y_SHEET, 0.0), nxt=bad_left
    )
    with pytest.raises(RuntimeError, match="does not match expected hole"):
        drawing._connect_hole_row_centerline(object(), _FakeView(bad_right))

    # Build guards auto_center_marks against template duplication and invokes row connector.
    source = Path(drawing.__file__).read_text(encoding="utf-8")
    assert "_center_mark_count(front) == 0" in source
    assert "_connect_hole_row_centerline(adapter, front)" in source

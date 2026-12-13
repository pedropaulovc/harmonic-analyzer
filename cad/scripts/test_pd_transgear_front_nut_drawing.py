"""Offline contracts for the transgear front nut (MHA-PD-29) and its drawing."""

from __future__ import annotations

import inspect
import math
import re
import tomllib
from pathlib import Path

import pytest
import yaml

import _config
import build_pd_transgear_front_nut as part
import draw_pd_transgear_front_nut as drawing
import pd_transgear_front_nut_spec as spec
import pd_transgear_pin_spec as pin
import pd_transgear_thrust_washer_spec as washer
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _inch_wall_limits import WALL_FLOOR_MM
from _layout_geometry import ARROW_TEXT_CLEARANCE_M, Box, LeaderSegment, proper_crossing
from _paths import CAD_ROOT
from _surface_finish import MACHINED_UM, surface_finish_by_key

MM_PER_IN = 25.4


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-front-nut.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-front-nut.pdf")
    assert drawing.PNG.as_posix().endswith("/png/pd-transgear-front-nut_drawing.png")
    row = DRAWINGS_BY_NAME["pd_transgear_front_nut"]
    assert row.script == Path(drawing.__file__).resolve()
    assert row.layout is DrawingLayout.LANDSCAPE
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_has_one_view() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.END_KEEP) | set(drawing.PROFILE_KEEP) == marked
    assert not set(drawing.END_KEEP) & set(drawing.PROFILE_KEEP)
    assert spec.REFERENCE_DIMENSIONS == frozenset()


def test_the_hidden_reference_sketches_carry_printed_dimensions() -> None:
    """The Hole Wizard's placement sketches print nothing: the spanner circle
    and the set screw's station ride hidden reference sketches named as the
    spec marks them."""
    assert set(part.REFERENCE_SKETCHES) <= set(spec.DRAWING_DIMENSIONS)
    assert spec.DRAWING_DIMENSIONS["SpannerHoles"] == {"SpannerCircle"}
    assert spec.DRAWING_DIMENSIONS["SetScrewTap"] == {"SetScrewStation"}


def test_no_dimension_carries_a_model_band() -> None:
    """Every printed size takes its title-block row."""
    assert model_toleranced_dimensions(part) == {}


def test_volume_budget_matches_the_turned_profile() -> None:
    r = spec.OD / 2.0
    bevel = math.pi * spec.BEVEL_AXIAL * spec.BEVEL_RADIAL * (r - spec.BEVEL_RADIAL / 3.0)
    assert part.V_BODY == pytest.approx(math.pi * r * r * spec.LENGTH - bevel)
    assert 0.0 < part.V_SET_SCREW < part.V_SPANNER < part.V_THREAD
    assert part.V_TOTAL > 0.8 * part.V_BODY
    assert spec.FACE_DIA == pytest.approx(spec.OD - 2.0 * spec.BEVEL_RADIAL, abs=1e-6)


def test_the_bevel_is_a_20_degree_cone_printed_by_its_axial_leg() -> None:
    assert spec.BEVEL_ANGLE_DEG == 20.0
    assert spec.BEVEL_AXIAL == pytest.approx(0.04 * MM_PER_IN)
    assert spec.DRAWING_PRECISION_BY_NAME["BevelAngle"] == 0
    assert spec.DRAWING_PRECISION_BY_NAME["BevelAxial"] == 2


def test_the_bevel_axial_text_stands_outside_its_narrow_extension_lines() -> None:
    """The .04 bevel leg spans only 5.08 mm at 5:1, narrower than the text
    itself: offset the text right of the bevel-foot extension line and outside
    arrowhead so neither extension line nor dimension line strikes '.04'."""
    x, y = drawing.PROFILE_KEEP["BevelAxial"]
    gap = drawing._BEVEL_FOOT_X - drawing._PROFILE_FRONT_X
    assert gap == pytest.approx(spec.BEVEL_AXIAL * drawing._S, abs=1e-9)
    assert gap < 0.006  # narrower than '.04' text width
    # Right of the bevel-foot extension line with room for the outside arrow
    # (~3.5 mm) plus half the '.04' text (~3.5 mm) and air.
    assert x - drawing._BEVEL_FOOT_X >= 0.012
    assert x < drawing._PROFILE_REAR_X
    assert y > drawing._PROFILE_TOP + ARROW_TEXT_CLEARANCE_M


def test_the_bevel_angle_is_drawn_exact_and_printed_in_its_own_wedge() -> None:
    """The profile's face edge stands at the spec's angle (the driving angle
    is verified against it), and the sheet's text sits in the wedge between
    the bevel and the O.D. run on past its foot, not in the supplement's."""
    drawn = math.degrees(math.atan2(part.OD_R - part._BEVEL_EDGE_U, spec.BEVEL_AXIAL))
    assert drawn == pytest.approx(spec.BEVEL_ANGLE_DEG, abs=1e-9)
    foot_x = drawing.profile_x(spec.LENGTH - spec.BEVEL_AXIAL)
    x, y = drawing.PROFILE_KEEP["BevelAngle"]
    below_od = math.degrees(math.atan2(drawing._PROFILE_TOP - y, foot_x - x))
    assert 0.0 < below_od < spec.BEVEL_ANGLE_DEG
    assert x < drawing._PROFILE_FRONT_X


def test_holes_are_native_wizard_specs() -> None:
    assert (spec.TAP_SPEC.kind, spec.TAP_SPEC.size, spec.TAP_SPEC.end) == (
        "tapped",
        "#4-40",
        "through_all",
    )
    assert (spec.SPANNER_HOLE_SPEC.kind, spec.SPANNER_HOLE_SPEC.size) == (
        "drilled_fractional",
        "1/16",
    )
    assert spec.SPANNER_HOLE_SPEC.end == "blind"
    assert spec.SET_SCREW_TAP_SPEC.size == "#0-80"
    assert spec.SET_SCREW_TAP_SPEC.end == "through_next"
    assert spec.SPANNER_HOLE_ANGLES_DEG == (0.0, 180.0)
    assert spec.SET_SCREW_AZIMUTH_DEG == 90.0


def test_each_wall_under_the_floor_is_stated_at_its_quoted_value() -> None:
    """Rule 20: each shortfall prints as a plain fact at the value the owner
    exception quotes, which the worst case never falls under, and no lip is
    under .020."""
    texts = {
        "RV-01": (drawing.SPANNER_WALL_TEXT, "TO O.D."),
        "RV-02": (drawing.SPANNER_WALL_TEXT, "TO BEVEL EDGE"),
        "RV-03": (drawing.SPANNER_WALL_TEXT, "TO THREAD"),
        "RV-04": (drawing.SET_SCREW_WALL_TEXT, "TO BEVEL"),
    }
    for exception_id, worst, quoted in spec.MINOR_EXCEPTIONS.values():
        text, where = texts[exception_id]
        value = f"{quoted / MM_PER_IN:.3f}".lstrip("0")
        assert f"WALL {value} MIN {where}" in text
        assert worst >= quoted - 1e-9
        assert quoted >= spec.LIP_MIN - 1e-9
        assert quoted < WALL_FLOOR_MM
    for text in (drawing.SPANNER_WALL_TEXT, drawing.SET_SCREW_CALLOUT_BELOW):
        for banned in ("EXCEPTION", "ACCEPTED", "RULING", "POLICY", "RULE"):
            assert banned not in text


def test_machinist_exceptions_cover_every_minor_wall() -> None:
    from machinist_exceptions import load_exceptions

    exceptions = {
        entry.id: entry
        for entry in load_exceptions(_config.CONFIG_DIR, "pd-transgear-front-nut", "part")
    }
    assert set(exceptions) == {
        exception_id for exception_id, _w, _q in spec.MINOR_EXCEPTIONS.values()
    }
    for exception_id, _worst, quoted in spec.MINOR_EXCEPTIONS.values():
        entry = exceptions[exception_id]
        assert entry.kind == "minor"
        assert "delegated ruling 2026-11-30 (Main), #3902, design F, pending the owner" in entry.reason
        assert f"{quoted / MM_PER_IN:.3f}".lstrip("0") in entry.where


def test_the_spot_is_drilled_at_assembly_not_on_the_sheet() -> None:
    sheet_text = "\n".join(
        (drawing.SPANNER_WALL_TEXT, drawing.SET_SCREW_CALLOUT_BELOW, drawing.DRAWING_NOTES)
    )
    assert "SPOT" not in sheet_text
    assert "3/64" not in sheet_text


def test_the_rear_face_runs_machined_on_the_washer() -> None:
    faces = {control.key: control for control in spec.SURFACE_FINISHES}
    assert set(faces) == {"washer_face"}
    control = faces["washer_face"]
    assert control.roughness_um == MACHINED_UM
    assert (tuple(control.face.normal), control.face.offset_mm) == ((0.0, 0.0, -1.0), 0.0)
    assert re.search(rf"(?<![\w-]){re.escape(washer.NUMBER)}(?![\w-])", control.production_method)


def test_rear_face_symbol_attaches_to_the_profile_right_end() -> None:
    """The profile turns *Top a quarter turn: model +Z runs LEFT, so the rear
    face (z 0) is the right end."""
    assert drawing.PROFILE_ANGLE == pytest.approx(-0.5 * math.pi)
    assert drawing.REAR_FACE_PICK[0] == pytest.approx(drawing.profile_x(0.0))
    radius = abs(drawing.REAR_FACE_PICK[1] - drawing.PROFILE_CENTER[1]) / drawing._S
    assert spec.TAP_DRILL_DIA / 2.0 < radius < spec.OD / 2.0


# Run 20261130T215040293Z's audit (sheet metres): the rear-face finish's
# symbol stood at (230.0, 145.5) mm with 2.5 mm text, its method row's text
# boxed [235.0,153.2]..[271.2,155.8] mm, and the O.D. dimension line ran at
# x 244.0 mm over the profile's full height, through that row.
_RUN5_FINISH_SYMBOL = (0.2300, 0.1455)
_RUN5_FINISH_HEIGHT = 0.0025
_RUN5_METHOD = "THRUST ON MHA-PD-30"
_RUN5_METHOD_BOX = Box(0.2350, 0.1532, 0.2712, 0.1558)
_RUN5_NUT_OD_X = 0.2440
# SolidWorks' own notes beside the two taps' callouts on that run.
_RUN5_TAP_NOTES = ("#4-40 Tapped Hole", "#0-80 Tapped Hole")


def _finish_method_box(
    symbol: tuple[float, float] = drawing.REAR_FACE_SYMBOL,
) -> Box:
    """The method row's text, offset from ``symbol`` and advanced per
    character as run 5 measured it, scaled to the drawing's text height."""
    sx, sy = symbol
    k = drawing.FINISH_CHAR_HEIGHT / _RUN5_FINISH_HEIGHT
    advance = _RUN5_METHOD_BOX.width / (len(_RUN5_METHOD) * _RUN5_FINISH_HEIGHT)
    method = surface_finish_by_key(spec.SURFACE_FINISHES, "washer_face").production_method
    left = sx + (_RUN5_METHOD_BOX.xmin - _RUN5_FINISH_SYMBOL[0]) * k
    return Box(
        left,
        sy + (_RUN5_METHOD_BOX.ymin - _RUN5_FINISH_SYMBOL[1]) * k,
        left + len(method) * drawing.FINISH_CHAR_HEIGHT * advance,
        sy + (_RUN5_METHOD_BOX.ymax - _RUN5_FINISH_SYMBOL[1]) * k,
    )


def test_the_od_dimension_line_stands_clear_of_the_finish_method_row() -> None:
    """Run 20261130T215040293Z: the O.D.'s dimension line, 20 mm right of
    the rear face, ran through "THRUST ON MHA-PD-30" (text-on-line).  It
    now stands right of the row, clear of the iso note."""
    run5_box = _finish_method_box(_RUN5_FINISH_SYMBOL)
    # The model reproduces run 5's box from the symbol run 5 placed (the
    # audit prints 0.1 mm).
    assert spec.REAR_FACE_TARGET == _RUN5_METHOD
    assert drawing.FINISH_CHAR_HEIGHT == _RUN5_FINISH_HEIGHT
    for got, want in zip(
        (run5_box.xmin, run5_box.ymin, run5_box.xmax, run5_box.ymax),
        (_RUN5_METHOD_BOX.xmin, _RUN5_METHOD_BOX.ymin,
         _RUN5_METHOD_BOX.xmax, _RUN5_METHOD_BOX.ymax),
        strict=True,
    ):
        assert got == pytest.approx(want, abs=1e-4)
    # The failing case: run 5's line crossed the row.
    assert run5_box.xmin < _RUN5_NUT_OD_X < run5_box.xmax
    box = _finish_method_box()
    # The dimension line spans the O.D.; the row lies inside that span.
    assert drawing._PROFILE_BOTTOM < box.ymin < box.ymax < drawing._PROFILE_TOP
    x = drawing.PROFILE_KEEP["NutOd"][0]
    assert x - _RUN6_OD_TEXT_LEFT_OF_LINE[0] - box.xmax >= ARROW_TEXT_CLEARANCE_M
    assert x - box.xmax >= ARROW_TEXT_CLEARANCE_M
    # Its vertical text (one cap height either side of the line) stays
    # well left of the isometric's note.
    assert x + drawing.FINISH_CHAR_HEIGHT + ARROW_TEXT_CLEARANCE_M < drawing.ISO_NOTE_XY[0]


def test_rear_face_finish_has_angled_arrowed_leader_and_no_iso_21920_dash() -> None:
    """At +6 mm right of the rear face, SolidWorks' ~6.35 mm bent shoulder
    reached the vertical edge and buried the arrowhead vertically along it,
    while ISO 21920-1 added a short profile dash above the triangle.  The
    symbol now stands far enough right for a clear diagonal arrowed leader
    and selects ISO 1302:2002 (no profile dash)."""
    dx = drawing.REAR_FACE_SYMBOL[0] - drawing.REAR_FACE_PICK[0]
    dy = drawing.REAR_FACE_PICK[1] - drawing.REAR_FACE_SYMBOL[1]
    bent_shoulder_m = 0.00635
    diagonal_dx = dx - bent_shoulder_m
    assert diagonal_dx >= 0.008  # clear angled run left of the bent shoulder
    assert dy >= 0.005
    angle_deg = math.degrees(math.atan2(dy, diagonal_dx))
    assert 20.0 <= angle_deg <= 60.0
    source = inspect.getsource(drawing.build)
    assert "_use_iso_1302_2002_surface_finish(drawing_model)" in source
    assert "leader_attach_xy=REAR_FACE_PICK" in source
    helper_source = inspect.getsource(drawing._use_iso_1302_2002_surface_finish)
    assert "swDetailingSFSymbolStandard" in helper_source
    assert "swDetailingSFSymbolStandard_1302_2002" in helper_source


def test_solidworks_tapped_hole_notes_are_swept_not_placed() -> None:
    """Run 20261130T215040293Z printed SolidWorks' "<size> Tapped Hole" note
    beside each tap, across the end view's outline and centre mark and the
    O.D. dimension line.  Each callout already states its thread, so the
    final sweep deletes exactly one note per tap and none of the sheet's own
    text."""
    taps = (spec.TAP_SPEC, spec.SET_SCREW_TAP_SPEC)
    assert _RUN5_TAP_NOTES == tuple(f"{tap.size} Tapped Hole" for tap in taps)
    assert all(drawing.TAPPED_HOLE_NOTE in note for note in _RUN5_TAP_NOTES)
    assert drawing.TAPPED_HOLE_NOTES == len(taps)
    own_text = (
        drawing.SPANNER_WALL_TEXT,
        drawing.SET_SCREW_CALLOUT_BELOW,
        drawing.DRAWING_NOTES,
        spec.REAR_FACE_TARGET,
    )
    assert all(drawing.TAPPED_HOLE_NOTE not in text for text in own_text)
    source = inspect.getsource(drawing.build)
    assert "redundant_note_substrings=(TAPPED_HOLE_NOTE,)" in source
    assert "expected_redundant_notes=TAPPED_HOLE_NOTES" in source


def test_the_set_screw_pick_lies_on_its_rim_on_the_axis_line() -> None:
    assert drawing.profile_x(spec.SET_SCREW_STATION) > drawing.profile_x(spec.LENGTH)
    assert spec.SET_SCREW_STATION + spec.SET_SCREW_TAP_DRILL_DIA / 2.0 < (
        spec.LENGTH - spec.BEVEL_AXIAL
    )


def test_engagement_and_tip_hold_the_design_f_numbers() -> None:
    assert spec.ENGAGEMENT_D >= spec.ENGAGEMENT_FLOOR_D
    # .171: the MHA-PD-30 washer's .XX thickness band moves the nut on the tail.
    assert spec.ENGAGEMENT_WORST == pytest.approx(0.171 * MM_PER_IN, abs=0.002 * MM_PER_IN)
    assert spec.TIP_PROUD == pytest.approx(0.074 * MM_PER_IN, abs=1e-4)
    assert spec.THREAD == pin.TAIL_THREAD


def test_check_register_names_the_spec_checks() -> None:
    path = CAD_ROOT / "config" / "checks" / "pd-transgear-front-nut-spec.yaml"
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["checks"]
    source = Path(spec.__file__).read_text(encoding="utf-8")
    assert all(entry["check"] in source for entry in entries)
    assert {"wall", "thread"} <= {entry["kind"] for entry in entries}


def test_sheet_text_stays_short() -> None:
    for text in (drawing.SPANNER_WALL_NOTE, drawing.SET_SCREW_CALLOUT_BELOW):
        lines = text.splitlines()
        assert len(lines) <= 4
        assert all(len(line) <= 70 for line in lines)


def test_spanner_walls_move_to_note_1_which_their_callout_flags() -> None:
    """Run 20261130T233409731Z's spanner callout carried three rows of words
    under its size line (rule 7 allows two).  The three stated walls now sit
    in numbered note 1, the sheet's one note, and the callout flags it."""
    assert drawing.SPANNER_CALLOUT_BELOW == f"SEE NOTE {drawing.SPANNER_WALL_NOTE_NUMBER}"
    for below in (drawing.SPANNER_CALLOUT_BELOW, drawing.SET_SCREW_CALLOUT_BELOW):
        assert len(below.splitlines()) <= 2
    note = drawing.SPANNER_WALL_NOTE.splitlines()
    assert note[0].startswith(f"{drawing.SPANNER_WALL_NOTE_NUMBER}. 2X SPANNER HOLES: ")
    for wall in spec.SPANNER_WALL_TEXT.splitlines():
        assert sum(wall in line for line in note) == 1
    assert drawing.DRAWING_NOTES == drawing.SPANNER_WALL_NOTE
    source = inspect.getsource(drawing.build)
    assert "SPANNER_WALL_TEXT" not in source
    assert "_set_callout_below(spanner_callout, SPANNER_CALLOUT_BELOW" in source
    assert "add_note(adapter, DRAWING_NOTES, *NOTES_XY)" in source
    # The note's corner stands inside the sheet's left border, under the
    # spanner callout.
    assert drawing.NOTES_XY[0] > 0.0127
    assert drawing.NOTES_XY[1] < drawing.SPANNER_CALLOUT_XY[1] - 0.020


# Run 20261130T233409731Z's native definitions, as the callouts resolved
# them: the spanner holes' one row, the set screw's drill row.
_RUN6_SPANNER_ROW = "2X <MOD-DIAM><hw-diam> <HOLE-DEPTH><hw-depth>"


def test_the_spanner_callout_reads_size_process_depth() -> None:
    """Run 20261130T233409731Z printed '1/16 DRILL 2X Ø.063 ↧ .09': the
    process and count ahead of the size (rule 26) and the 1/16 rounded
    (rule 3).  It now reads 2X Ø.0625 (1/16 DRILL) ↧ .09."""
    assert drawing.SPANNER_DRILL_TEXT == "(1/16 DRILL)"
    assert drawing.SPANNER_CALLOUT_PRECISION == {
        "hw-diam": spec.SPANNER_HOLE_PLACES,
        "hw-depth": spec.SPANNER_HOLE_DEPTH_PLACES,
    }
    size = f"{spec.SPANNER_HOLE_DIA / MM_PER_IN:.{spec.SPANNER_HOLE_PLACES}f}".lstrip("0")
    assert size == ".0625" == f"{1 / 16:.4f}".lstrip("0")
    definitions = {5: _RUN6_SPANNER_ROW, 6: "", 7: "", 8: ""}
    rewritten = drawing.drill_after_size(definitions, "hw-diam", drawing.SPANNER_DRILL_TEXT)
    assert rewritten[5] == "2X <MOD-DIAM><hw-diam> (1/16 DRILL) <HOLE-DEPTH><hw-depth>"
    assert {part: rewritten[part] for part in (6, 7, 8)} == {6: "", 7: "", 8: ""}
    with pytest.raises(RuntimeError):
        drawing.drill_after_size(rewritten, "hw-diam", drawing.SPANNER_DRILL_TEXT)
    with pytest.raises(RuntimeError):
        drawing.drill_after_size({5: "2X <MOD-DIAM>.0625"}, "hw-diam", "(1/16 DRILL)")
    assert "process=" not in inspect.getsource(drawing.build)


def test_the_0_80_tap_drill_prints_the_shop_3_64_exact() -> None:
    """Run 20261130T233409731Z printed the #0-80 tap drill Ø.05.  The plan
    and the shop run a 3/64 drill (.0469): the callout prints that exact
    decimal and names the drill after it."""
    shop = tomllib.loads(
        (CAD_ROOT / "process" / "shop" / "common.toml").read_text(encoding="utf-8")
    )
    plan = tomllib.loads(
        (CAD_ROOT / "process" / "pd_transgear_front_nut" / "plan.toml").read_text(
            encoding="utf-8"
        )
    )
    drill = shop["tools"]["drill-3-64"]
    assert "drill-3-64" in {tool["ref"] for tool in plan["tools"]}
    assert drill["description"].startswith(f"{spec.SET_SCREW_TAP_DRILL} (.0469 in)")
    assert spec.SET_SCREW_TAP_DRILL_DIA == pytest.approx(drill["diameter_mm"], abs=0.001)
    printed = f"{spec.SET_SCREW_TAP_DRILL_DIA / MM_PER_IN:.{spec.SET_SCREW_TAP_PLACES}f}"
    assert printed.lstrip("0") == ".0469"
    assert f"{drill['diameter_mm'] / MM_PER_IN:.4f}" == printed
    assert drawing.SET_SCREW_DRILL_TEXT == f"({spec.SET_SCREW_TAP_DRILL} DRILL)"
    for variable in drawing._TAP_DRILL_VARIABLES:
        rewritten = drawing.drill_after_size(
            {5: "", 6: "", 7: f"<MOD-DIAM><{variable}> <hw-thru>", 8: ""},
            variable,
            drawing.SET_SCREW_DRILL_TEXT,
        )
        assert rewritten[7] == f"<MOD-DIAM><{variable}> (3/64 DRILL) <hw-thru>"
    source = inspect.getsource(drawing.build)
    assert "{set_screw_drill: SET_SCREW_TAP_PLACES}" in source


def test_the_4_40_leader_stops_on_the_near_rim_clear_of_the_spanner_circle() -> None:
    """Run 20261130T233409731Z: the #4-40 callout's leader ran from the
    bore's far rim, through its centre, to the shelf at (68.4, 214.4) mm and
    crossed the Ø.28's dimension line (81.4,152.6)->(88.6,187.4) mm.  The
    near-side leader stops on the rim facing its shelf and clears it."""
    shelf = (0.0684, 0.2144)
    spanner_dim = LeaderSegment("SpannerCircle", "dim", 0.0814, 0.1526, 0.0886, 0.1874)
    run6 = LeaderSegment("RD1", "dim", 0.0870, 0.1647, *shelf)
    assert proper_crossing(run6, spanner_dim, tol=1e-5) is not None
    cx, cy = drawing.END_CENTER
    r = spec.TAP_DRILL_DIA * drawing._S / 2.0
    angle = math.atan2(shelf[1] - cy, shelf[0] - cx)
    rim = (cx + r * math.cos(angle), cy + r * math.sin(angle))
    near = LeaderSegment("RD1", "dim", *rim, *shelf)
    assert proper_crossing(near, spanner_dim, tol=1e-5) is None
    assert "set_near_side_diameter(" in inspect.getsource(drawing.build)


# Standard view frames as (sheet right, sheet up) in model axes.
_VIEW_FRAMES = {
    "*Front": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "*Top": ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),
}
_TOWARD_READER = {"*Front": (0.0, 0.0, 1.0), "*Top": (0.0, 1.0, 0.0)}


def _turned_frame(orientation: str, angle: float) -> tuple[tuple[float, ...], ...]:
    """The model vectors a view turned ``angle`` (counter-clockwise) shows
    at sheet right and sheet up."""
    right, up = _VIEW_FRAMES[orientation]
    c, s = math.cos(angle), math.sin(angle)
    return (
        tuple(c * r - s * u for r, u in zip(right, up, strict=True)),
        tuple(s * r + c * u for r, u in zip(right, up, strict=True)),
    )


def _on_sheet(frame: tuple[tuple[float, ...], ...], vector: tuple[float, ...]) -> tuple[float, float]:
    right, up = frame
    return (
        sum(a * b for a, b in zip(vector, right, strict=True)),
        sum(a * b for a, b in zip(vector, up, strict=True)),
    )


def test_the_end_view_projects_from_the_profile() -> None:
    """Run 20261130T233409731Z (blocker, 3/3 runs): the unturned end view
    put the spanner holes on the horizontal centreline the profile projects
    the tap onto, against the iso, which shows the tap 90° from them as the
    model cuts it (holes on ±X, tap on +Y).  Turned with the profile, the
    end view reads the profile's up and shows the tap's side, +Y, facing it."""
    profile = _turned_frame("*Top", drawing.PROFILE_ANGLE)
    end = _turned_frame("*Front", drawing.END_ANGLE)
    tap = (0.0, 1.0, 0.0)  # SET_SCREW_AZIMUTH_DEG on local +Y
    assert spec.SET_SCREW_AZIMUTH_DEG == 90.0
    assert _on_sheet(profile, (0.0, 0.0, 1.0)) == pytest.approx((-1.0, 0.0))  # +Z left
    assert profile[1] == pytest.approx(end[1])  # one up across the two views
    # Third angle, left of the profile: its right side faces the profile's reader.
    assert end[0] == pytest.approx(_TOWARD_READER["*Top"])
    assert _on_sheet(end, tap) == pytest.approx((1.0, 0.0))
    assert _on_sheet(profile, tap) == pytest.approx((0.0, 0.0))  # faces the reader
    for angle in spec.SPANNER_HOLE_ANGLES_DEG:
        hole = (math.cos(math.radians(angle)), math.sin(math.radians(angle)), 0.0)
        assert _on_sheet(end, hole)[0] == pytest.approx(0.0)  # vertical centreline
    # The failing case: run 6's unturned *Front read +Y up, not the profile's -X.
    assert _turned_frame("*Front", 0.0)[1] != pytest.approx(profile[1])
    # The spanner callout's pick is the lower (+X) hole's bottom rim.
    cx, cy = drawing.END_CENTER
    hx, hy = _on_sheet(end, (spec.SPANNER_CIRCLE_DIA / 2.0, 0.0, 0.0))
    assert (hx, hy) == pytest.approx((0.0, -spec.SPANNER_CIRCLE_DIA / 2.0))
    rim = (cx, cy + (hy - spec.SPANNER_HOLE_DIA / 2.0) * drawing._S)
    assert drawing.SPANNER_EDGE_XY == pytest.approx(rim)


# Run 20261130T233409731Z's callout text, 3.5 mm Century Gothic, relative to
# its callout point (sheet m): rows centred on it, baselines +5.5, -0.1,
# -5.6 and -11.2 mm; the shelf under the bottom row runs 1.6 mm past the
# widest row.  The O.D.'s vertical text stood 7.17..3.67 mm left of its line.
_RUN6_TEXT_HEIGHT = 0.0035
_RUN6_ROW_BASELINES = (0.0055, -0.0001, -0.0056, -0.0112)
_RUN6_SHELF_OVERHANG = 0.0016
_RUN6_OD_TEXT_LEFT_OF_LINE = (0.00717, 0.00367)
_RUN6_DIAMETER_GLYPH = 0.00528
_RUN6_WALL_ROW_ADVANCE = 0.0544 / len("WALL .024 MIN TO BEVEL")
_RUN6_SET_SCREW_ROW_WIDTHS = (0.0330, 0.0416, 0.0544)  # thread, THRU INTO, WALL
_RUN6_SET_SCREW_LEADER = LeaderSegment("RD1", "dim", 0.2113, 0.1730, 0.2125, 0.2274)


def _set_screw_block() -> tuple[Box, tuple[float, float]]:
    """The set screw's four rows and its shelf's near (left) end."""
    x, y = drawing.SET_SCREW_CALLOUT_XY
    drill_row = f" .0469 {drawing.SET_SCREW_DRILL_TEXT} THRU"
    widest = max(
        _RUN6_DIAMETER_GLYPH + len(drill_row) * _RUN6_WALL_ROW_ADVANCE,
        *_RUN6_SET_SCREW_ROW_WIDTHS,
    )
    bottom = y + min(_RUN6_ROW_BASELINES)
    block = Box(
        x - widest / 2.0,
        bottom,
        x + widest / 2.0,
        y + max(_RUN6_ROW_BASELINES) + _RUN6_TEXT_HEIGHT,
    )
    return block, (block.xmin - _RUN6_SHELF_OVERHANG, bottom)


def test_the_set_screw_leader_leaves_by_the_rear_face_clear_of_the_od() -> None:
    """Run 20261130T233409731Z: the set screw's leader climbed from the tap
    over the top of the profile (25.6 mm over the part, 13.0 past its
    shortest approach) and crossed the O.D.'s upper extension line.  It now
    leaves for the rear face, the nearest edge, to a callout standing
    between the O.D.'s extension lines and left of its text."""
    block, shelf = _set_screw_block()
    od_x = drawing.PROFILE_KEEP["NutOd"][0]
    top_extension = LeaderSegment(
        "NutOd", "dim", drawing._BEVEL_FOOT_X, drawing._PROFILE_TOP, od_x + 0.001, drawing._PROFILE_TOP
    )
    assert proper_crossing(_RUN6_SET_SCREW_LEADER, top_extension, tol=1e-5) is not None
    # Between the extension lines, above the finish's method row.
    assert drawing._PROFILE_TOP - block.ymax >= ARROW_TEXT_CLEARANCE_M
    assert block.ymin - _finish_method_box().ymax >= ARROW_TEXT_CLEARANCE_M
    # Left of the O.D.'s text, right of the rear face.
    assert od_x - _RUN6_OD_TEXT_LEFT_OF_LINE[0] - block.xmax >= ARROW_TEXT_CLEARANCE_M
    assert shelf[0] > drawing._PROFILE_REAR_X + ARROW_TEXT_CLEARANCE_M
    # The leader: from the tap's rim toward the shelf's near end.
    hx, hy = drawing.profile_x(spec.SET_SCREW_STATION), drawing.PROFILE_CENTER[1]
    r = spec.SET_SCREW_TAP_DRILL_DIA * drawing._S / 2.0
    angle = math.atan2(shelf[1] - hy, shelf[0] - hx)
    rim = (hx + r * math.cos(angle), hy + r * math.sin(angle))
    leader = LeaderSegment("RD1", "dim", *rim, *shelf)
    assert proper_crossing(leader, top_extension, tol=1e-5) is None
    assert rim[1] > hy and shelf[1] > hy  # above the axis centreline
    # Over the part only to the rear face: within its shortest approach
    # plus the audit's 10 mm detour.
    over = (drawing._PROFILE_REAR_X - rim[0]) / math.cos(angle)
    shortest = drawing._PROFILE_REAR_X - (hx + r)
    assert over <= shortest + 0.010
    assert block.ymin < drawing._PROFILE_TOP  # beside the profile, not above it


def test_the_spanner_callout_and_circle_clear_the_turned_end_view() -> None:
    """The spanner callout sits below-right of its lower hole, under the
    O.D.; the Ø.28's line runs clear of both holes."""
    cx, cy = drawing.END_CENTER
    od_bottom = cy - spec.OD * drawing._S / 2.0
    x, y = drawing.SPANNER_CALLOUT_XY
    assert y + max(_RUN6_ROW_BASELINES[:2]) + _RUN6_TEXT_HEIGHT <= od_bottom - ARROW_TEXT_CLEARANCE_M
    assert x > drawing.SPANNER_EDGE_XY[0]
    kx, ky = drawing.END_KEEP["SpannerCircle"]
    direction = math.atan2(ky - cy, kx - cx)
    r_circle = spec.SPANNER_CIRCLE_DIA * drawing._S / 2.0
    r_hole = spec.SPANNER_HOLE_DIA * drawing._S / 2.0
    for hole_y in (cy + r_circle, cy - r_circle):
        # Distance from each hole centre (on the vertical centreline) to the
        # Ø.28's diameter line through the centre.
        distance = abs(math.cos(direction) * (hole_y - cy))
        assert distance > r_hole + ARROW_TEXT_CLEARANCE_M
    thread = math.atan2(drawing.THREAD_CALLOUT_XY[1] - cy, drawing.THREAD_CALLOUT_XY[0] - cx)
    gap = abs(math.remainder(thread - direction, math.pi))
    assert gap > math.radians(30.0)


def test_registry_row_is_the_turned_brass_mha_pd_29() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == "MHA-PD-29"
    assert int(row["quantity"]) == 1
    assert "C36000" in row["material_specification"]
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"

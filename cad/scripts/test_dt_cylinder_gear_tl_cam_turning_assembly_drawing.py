"""Offline contracts for the cylinder gears' cam turning fixture kit (MHA-DT-12-TL-00)."""

from __future__ import annotations

import re

import pytest

import _buildgraph as bg
import _process_plans
import _shop_equipment
import _config
import _dt_cylinder_gear_tl_cam_turning_interference as interference
import draw_dt_cylinder_gear_tl_cam_turning_assembly as sheet
import dt_cylinder_gear_tl_cam_fixture_spec as fixture
from _assembly_contract import assembly_contract
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout

KIT = "dt_cylinder_gear_tl_cam_turning"
MEMBERS = {
    "dt_cylinder_gear_tl_cam_fixture",
    "dt_cylinder_gear_tl_vn_cam_stub",
    "dt_cylinder_gear_tl_cam_clock_pin",
    "dt_cylinder_gear_tl_vn_cam_clamp_screw",
    "dt_cylinder_gear_tl_cam_clamp_washer",
}


def test_kit_is_a_shop_fixture_holding_every_member_and_no_gear() -> None:
    assert set(bg.references_of(KIT)) == MEMBERS
    assert KIT not in bg.MACHINE_ASSEMBLIES
    assert "dt_cylinder_gear" not in bg.references_of(KIT)
    contract = assembly_contract("dt-cylinder-gear-tl-cam-turning")
    assert contract.number == sheet.DRAWING_NUMBER == "MHA-DT-12-TL-00"
    assert contract.free_dof == 0
    assert contract.drawing_unit == "in"
    entry = DRAWINGS_BY_NAME["dt_cylinder_gear_tl_cam_turning_assembly"]
    assert entry.source_kind == "assembly" and entry.part == KIT
    assert entry.layout is DrawingLayout.LANDSCAPE
    for machine in bg.MACHINE_ASSEMBLIES:
        assert not MEMBERS & set(bg.references_of(machine)), machine


def test_bom_lists_every_member_once_with_its_number() -> None:
    stems = {stem.replace("-", "_") for stem in sheet.BOM_COMPONENTS}
    assert stems == MEMBERS
    assert sorted(sheet.BOM_ITEMS.values()) == ["1", "2", "3", "4", "5"]
    assert set(sheet.BOM_DESCRIPTIONS) == set(sheet.BOM_COMPONENTS)
    for stem in sheet.BOM_COMPONENTS:
        assert sheet.BOM_PART_NUMBERS[stem] == str(_config.parts(stem)["number"])
    assert len(set(sheet.BOM_PART_NUMBERS.values())) == len(sheet.BOM_COMPONENTS)


def test_the_kit_places_each_bought_part_on_its_hole() -> None:
    # The stub and washer stand on the throw axis, the pin on its station;
    # the kit frame stands the body's +Z up (+Y) and its +Y away (-Z).
    assert fixture.kit_point((1.0, 2.0, 3.0)) == (1.0, 3.0, -2.0)
    assert (fixture.STUB_BASE[0], fixture.STUB_BASE[2]) == pytest.approx(
        (0.0, fixture.STUB_OFFSET)
    )
    assert (fixture.PIN_BASE[0], fixture.PIN_BASE[2]) == pytest.approx(
        (fixture.PIN_X, -fixture.PIN_Y)
    )
    assert fixture.PIN_BASE[1] == pytest.approx(
        fixture.THICKNESS - fixture.PIN_HOLE_DEPTH
    )
    assert fixture.WASHER_BASE[1] > fixture.STUB_BASE[1] + fixture.DOWEL_LENGTH
    assert fixture.SCREW_SEAT[1] == pytest.approx(
        fixture.WASHER_BASE[1] + fixture.WASHER_MODEL_THICKNESS
    )
    assert 0.0 < fixture.SCREW_ENGAGEMENT < fixture.DOWEL_THREAD_DEPTH_MIN


def test_every_item_balloons_by_walking_its_own_body() -> None:
    # A side view draws each bought item's rims edge-on, where computed
    # anchors failed (runs 20261113T012650242Z, 20261113T042822797Z); item 2
    # walked in the isometric landed beside item 4 (run 20261114T221042598Z),
    # so items 1 and 2 walk in the front view, items 3-5 in the isometric.
    # No anchor is computed.
    assert sheet.FRONT_ITEMS == (sheet.BODY, sheet.STUB)
    assert set(sheet.ISO_ITEMS) == set(sheet.BOM_COMPONENTS) - set(sheet.FRONT_ITEMS)
    assert sheet.FRONT_ITEMS + sheet.ISO_ITEMS == sheet.BOM_COMPONENTS
    assert set(sheet.BALLOON_ANCHORS) == set(sheet.BOM_COMPONENTS)
    for stem, anchor in sheet.BALLOON_ANCHORS.items():
        assert anchor.point_mm is None, stem
        assert anchor.instance is None, stem


def test_top_and_front_views_are_one_projected_pair_and_labels_omit_the_sheet_scale() -> (
    None
):
    # Both views are placed by the register's face centre: one x, the top
    # view above, both at the sheet's own scale (run 20261113T085510850Z's
    # review: a 1:1 top view over a 2:1 right view turned 90 deg).
    assert sheet.TOP_CENTER[0] == sheet.FRONT_CENTER[0]
    assert sheet.TOP_CENTER[1] > sheet.FRONT_CENTER[1]
    for caption in (sheet.TOP_CAPTION, sheet.FRONT_CAPTION, sheet.EXPLODED_CAPTION):
        assert not re.search(r"\d:\d", caption), caption
    # Both views hide items 4 and 5 and say so; the front caption sits under
    # its view (item 1's back face at FRONT_CENTER y - THICKNESS).
    for caption in (sheet.TOP_CAPTION, sheet.FRONT_CAPTION):
        assert "ITEMS 4 AND 5 OFF" in caption
    assert (
        sheet.FRONT_CAPTION_XY[1] < sheet.FRONT_CENTER[1] - fixture.THICKNESS / 1000.0
    )
    # Item 2's balloon circle stands right of the stub, above item 1's face
    # and under the top view's outline, each by more than a balloon radius.
    x, y = sheet.STUB_BALLOON_XY
    radius = 0.005
    assert y - radius > sheet.FRONT_CENTER[1] + fixture.STUB_STAND / 1000.0
    top_r = fixture.BODY_DIA / 2000.0
    dx = x - sheet.TOP_CENTER[0]
    assert y + radius < sheet.TOP_CENTER[1] - (top_r**2 - dx**2) ** 0.5
    assert x - radius > sheet.TOP_CENTER[0] + fixture.DOWEL_DIA / 2000.0
    # The steps start below the BOM and end above the title block (y <= .066
    # m at x >= .216 m).
    assert sheet.STEPS_XY[1] < sheet.BOM_ANCHOR[1] - 0.070
    lines = sheet.ONCE_STEPS.splitlines()
    assert sheet.STEPS_XY[1] - len(lines) * sheet.LINE_PITCH > 0.066
    assert max(map(len, lines)) <= sheet.STEP_WIDTH
    # Sheet 2 carries the setting table across the top, the throw's set-up on
    # the left (above the reference isometric), and the steps for each gear on
    # the right (above the title block), with generous whitespace separating
    # them; Sheet 3 carries the 2:1 exploded right view with its caption
    # directly underneath and its leader labels clear of the title block.
    assert sheet.SHEET_NAMES == (
        "ASSEMBLY",
        "SETTINGS AND FITTING STEPS",
        "EXPLODED VIEW",
    )
    setup = sheet.SETUP_STEPS.splitlines()
    each = sheet.GEAR_STEPS.splitlines()
    assert lines[1:] + setup[1:] + each[1:] == sheet.ASSEMBLY_STEPS.splitlines()[1:]
    assert setup[1].startswith(f"{sheet.THROW_ZERO_STEP}. ")
    assert each[1].startswith(f"{sheet.FIRST_GEAR_STEP}. ")
    assert "SHEET 2" in lines[0] and "SHEET 1" in setup[0]
    assert "FOR EACH GEAR" in each[0]
    assert max(map(len, setup + each)) <= sheet.SHEET2_STEP_WIDTH
    assert sheet.SETUP_STEPS_XY[1] < sheet.SETTING_TABLE_FLOOR
    assert sheet.GEAR_STEPS_XY[1] < sheet.SETTING_TABLE_FLOOR
    assert sheet.SETUP_STEPS_XY[1] - len(setup) * sheet.LINE_PITCH > sheet.REF_ISO_TOP_MAX
    assert sheet.GEAR_STEPS_XY[1] - len(each) * sheet.LINE_PITCH > sheet.TITLE_BLOCK_TOP
    right = sheet.GEAR_STEPS_XY[0] + sheet.SHEET2_STEP_WIDTH * sheet.STEP_CHAR_WIDTH
    assert right < sheet.SHEET_INNER_BORDER[2]
    assert sheet.GEAR_STEPS_XY[0] >= sheet.SETUP_STEPS_RIGHT + 0.015
    # Sheet 3: exploded view caption sits directly below the view (no prose
    # separating them), and all leader labels clear the title block.
    exploded_bottom = sheet._sheet_y(0.0)
    assert exploded_bottom - 0.020 <= sheet.CAPTION_XY[1] <= exploded_bottom - 0.005
    axis_top = sheet._sheet_y(sheet.SCREW_TOP_Y + sheet.AXIS_OVERRUN)
    assert axis_top < sheet.SHEET_INNER_BORDER[3] - sheet.TEXT_CLEARANCE
    tips = {
        text: (sheet.LABEL_COLUMN_X, sheet._sheet_y(tip[1]))
        for text, tip in sheet.LABEL_TIPS.items()
    }
    labels = sheet.label_boxes(sheet.exploded_label_positions(tips))
    label_top = max(labels[text][3] for text in sheet.LABEL_TIPS)
    label_bottom = min(labels[text][1] for text in sheet.LABEL_TIPS)
    assert labels[sheet.SCREW_LABEL][3] == label_top
    assert label_bottom > sheet.TITLE_BLOCK_TOP + sheet.TEXT_CLEARANCE
    assert label_top < sheet.SHEET_INNER_BORDER[3] - sheet.TEXT_CLEARANCE
    # Item 3's label stays level with or above its tip so its leader stays
    # above item 1's top face instead of crossing item 1's top-right corner.
    assert labels[sheet.PIN_LABEL][3] >= sheet._sheet_y(sheet._PIN_TOP)


def test_every_kit_setting_prints_in_the_setting_table_the_steps_cite() -> None:
    # Rule 22 (runs 20261118T083019774Z and 20261130T223906409Z): each
    # measurable setting or acceptance prints in the table with its value and
    # the instrument that reads it, as well as in its step, which cites it.
    assert sheet.SETTING_TABLE_HEADER == ("STEP", "SETTING", "VALUE", "READ WITH")
    rows = {row[1]: row for row in sheet.SETTING_TABLE_ROWS}
    calipers = "CALIPER DEPTH ROD"
    dti = "DIAL TEST INDICATOR"
    dti_blocks = "DIAL TEST INDICATOR + GAUGE BLOCKS"
    expected = {
        "ITEM 2 STAND": (sheet.STUB_PRESS_STEP, fixture.STUB_STAND_TEXT, calipers),
        # #3974: step 14's clearance names what it clears and its instrument.
        "JAW CLEARANCE": (sheet.GRIP_STEP, fixture.JAW_CLEARANCE_TEXT, calipers),
        "ITEM 3 TIP STAND": (sheet.PIN_STAND_STEP, fixture.PIN_STAND_TEXT, calipers),
        "ITEM 1 OD RUNOUT": (
            sheet.REGISTER_STEP,
            f"{fixture.REGISTER_TIR_TEXT} TIR",
            dti,
        ),
        "THROW CHECK": (
            sheet.THROW_CHECK_STEP,
            fixture.THROW_READING_BAND_TEXT,
            dti_blocks,
        ),
        "CROSS CENTRING": (sheet.CROSS_CHECK_STEP, fixture.REGISTER_TIR_TEXT, dti),
    }
    assert set(rows) == {*expected, "ITEM 2 THROW"}
    for name, (number, value, instrument) in expected.items():
        cited, _, printed, reader = rows[name]
        assert cited == str(number) and reader == instrument, name
        assert value in printed and value in _step(number), name
        assert "SETTING TABLE, SHEET 2" in _step(number), name
    throw = rows["ITEM 2 THROW"]
    assert throw[0] == f"{sheet.THROW_ZERO_STEP}-{sheet.THROW_CHECK_STEP + 1}"
    assert (
        fixture.inch_text(fixture.STUB_OFFSET, 4) in throw[2]
        and throw[3] == dti_blocks
    )
    assert fixture.THROW_STACK_TOTAL_TEXT in rows["THROW CHECK"][2]
    assert abs(fixture.THROW_STACK - 2.0 * fixture.STUB_OFFSET) < 1e-9
    assert not any("DTI" in cell for row in sheet.SETTING_TABLE_ROWS for cell in row)
    assert "FACE TO JAWS" in rows["JAW CLEARANCE"][2]
    assert sheet.SETTING_TABLE_TITLE.endswith(
        f"STEPS {sheet.STUB_PRESS_STEP}, {sheet.PIN_STAND_STEP} AND "
        f"{sheet.GRIP_STEP}-{sheet.CROSS_CHECK_STEP}"
    )
    # The table stands across the top of Sheet 2, clear of both borders and
    # above both fitting-step columns.
    assert sheet.SETTING_TABLE_XY[0] > sheet.SHEET_INNER_BORDER[0]
    assert sheet.SETTING_TABLE_FLOOR < sheet.SETTING_TABLE_XY[1] - 0.040
    assert sheet.SETUP_STEPS_XY[1] < sheet.SETTING_TABLE_FLOOR
    assert sheet.GEAR_STEPS_XY[1] < sheet.SETTING_TABLE_FLOOR


def _step(number: int) -> str:
    return sheet.STEPS[number - 1]


def test_one_sequence_each_check_follows_the_work_it_verifies() -> None:
    # Run 20261114T231845023Z's review (rule 22): a separate CHECKS block was
    # out of step with the work; one numbered sequence as the arbor kit has.
    for name in ("KIT_STEPS", "FITTING_STEPS", "ASSEMBLY_CHECKS", "CHECKS_XY"):
        assert not hasattr(sheet, name), name
    numbered = [
        line for line in sheet.ASSEMBLY_STEPS.splitlines() if re.match(r"^\d+\. ", line)
    ]
    assert [int(line.split(".")[0]) for line in numbered] == list(
        range(1, len(sheet.STEPS) + 1)
    )
    # Rule 22 (run 20261130T223906409Z's review): each step does one thing and
    # each remedy follows the check it answers.
    for number, step in enumerate(sheet.STEPS, start=1):
        if step.startswith("IF "):
            assert _step(number - 1).startswith("CHECK: "), number
    # The stub's press: item 1 warmed, item 2 oiled, the press (the ram on the
    # spacers), its check, then its slip branch (reject item 1 in the words of
    # its hole callout, restart the kit; no fallback bond). Owner ruling
    # 2026-11-30 (Q1 A).
    assert _step(1) == "WARM ITEM 1 WITH THE HEAT GUN."
    assert _step(2) == "OIL ITEM 2."
    assert sheet.STUB_PRESS_STEP == 3
    press = _step(sheet.STUB_PRESS_STEP)
    assert press.startswith("PRESS ITEM 2 IN FROM THE TOP VIEW'S FACE")
    assert fixture.STUB_SPACER_TEXT in press and fixture.STUB_STAND_TEXT in press
    assert _step(4) == "CHECK: ITEM 2 DOES NOT MOVE BY HAND."
    slip = _step(5)
    callout = f"PRESS FIT ON {fixture.kit_short_form(fixture.STUB_NUMBER)}"
    assert slip.startswith("IF ITEM 2 SLID IN OR MOVES BY HAND, ITEM 1 FAILS ITS ")
    assert callout in slip and callout in fixture.CALLOUTS_BELOW["StubHoleDia"]
    assert "MAKE A NEW ITEM 1" in slip and slip.endswith("REPEAT FROM STEP 1.")
    # The clock pin (TL-02) bonded with Loctite 638 (owner ruling 2026-11-30,
    # A): its shank slides in with no shake (TL-02's own acceptance). Degrease,
    # coat, push home, its stand checked, the cure, then the bond's bench
    # acceptance and its remedy (rule 23).
    bond = sheet.PIN_BOND_STEP
    assert bond == 6 and _step(bond) == "DEGREASE ITEM 3'S SHANK AND ITS HOLE."
    assert _step(bond + 1) == "COAT ITEM 3'S SHANK WITH LOCTITE 638."
    assert _step(bond + 2) == "PUSH ITEM 3 TO THE FLOOR OF ITS HOLE."
    wipe_step = _step(bond + 3)
    assert wipe_step.startswith("WIPE SQUEEZE-OUT")
    assert "ITEM 1'S GEAR-SEATING FACE" in wipe_step and "ITEM 3'S TIP" in wipe_step
    assert sheet.PIN_STAND_STEP == bond + 4
    assert _step(bond + 4).startswith("CHECK: ITEM 3'S TIP STANDS")
    hold_step = _step(bond + 5)
    assert "SEATED ON THE HOLE FLOOR" in hold_step
    assert "SQUARE AND ALIGNED IN ITS REAM" in hold_step
    assert "FIXTURE TIME" in hold_step
    assert "WIPE" not in hold_step and "CURE" not in hold_step
    assert _step(bond + 6) == "LET THE BOND CURE 24 H BEFORE LOAD."
    assert _step(bond + 7) == "CHECK: ITEM 3 DOES NOT TURN OR LIFT BY HAND."
    redo = _step(bond + 8)
    assert redo.startswith("IF ITEM 3 MOVES, PULL IT, CLEAN IT AND ITS HOLE")
    assert redo.endswith(f"REPEAT FROM STEP {bond}.")
    assert sheet.ASSEMBLY_STEPS.count("LOCTITE") == 1
    assert sheet.ASSEMBLY_STEPS.count("WIPE") == 1
    # Item 1 set in the 4-jaw with item 2 in line with a jaw pair, then
    # gripped with its face clear of the jaws (tooling panel 2026-11-30).
    assert "IN LINE WITH ONE JAW PAIR" in _step(bond + 9)
    grip = _step(bond + 10)
    assert sheet.GRIP_STEP == bond + 10
    assert grip.startswith("GRIP ITEM 1 BY ITS BACK")
    assert (
        f"{fixture.JAW_CLEARANCE_TEXT} OR MORE CLEAR OF THE JAWS' FRONT FACES" in grip
    )
    # The register set-up, then the throw set on item 2, its check and remedy.
    assert sheet.REGISTER_STEP == bond + 11 == sheet.THROW_ZERO_STEP - 1
    indicate = _step(sheet.REGISTER_STEP)
    assert f"Ø{fixture.BODY_DIA_TEXT} OD" in indicate
    assert f"{fixture.REGISTER_TIR_TEXT} TIR" in indicate
    assert "DIAL TEST INDICATOR" in indicate
    # The throw is read as a gap near the test indicator's zero, not swept
    # (Codjiflo, #2712): the indicator set on item 2 and zeroed where item 2
    # stands nearest, half a turn, the wrung stack, the check, the remedy.
    zero = _step(sheet.THROW_ZERO_STEP)
    assert "DIAL TEST INDICATOR" in zero and "ITEM 2" in zero
    assert "ZERO IT" in zero and "TURNS BACK" in zero
    assert "ITEM 2 TURNED TOWARD IT" in zero
    assert "HALF A TURN" in _step(sheet.THROW_ZERO_STEP + 1)
    stack = _step(sheet.THROW_CHECK_STEP - 1)
    assert "GAUGE BLOCKS" in stack and fixture.THROW_STACK_TEXT in stack
    assert f"({fixture.THROW_STACK_TOTAL_TEXT})" in stack
    assert sheet.THROW_CHECK_STEP == sheet.THROW_ZERO_STEP + 3
    check = _step(sheet.THROW_CHECK_STEP)
    assert check.startswith("CHECK: ")
    assert f"WITHIN {fixture.THROW_READING_BAND_TEXT} OF ZERO" in check
    assert "1 IN DIAL INDICATOR" not in sheet.ASSEMBLY_STEPS
    assert " TIR" not in "".join(sheet.STEPS[sheet.THROW_ZERO_STEP - 1 :])
    # The remedy's exit is the same adjustment, no rework of item 1; it
    # leaves all four jaws tight and returns to the zero.
    remedy = _step(sheet.THROW_CHECK_STEP + 1)
    assert remedy.startswith(f"IF STEP {sheet.THROW_CHECK_STEP} FAILS, ")
    assert "PAIR IN LINE WITH ITEM 2" in remedy and "TIGHTEN THE OTHER" in remedy
    assert remedy.endswith(f"REPEAT FROM STEP {sheet.THROW_ZERO_STEP}.")
    # The cross-axis check (tooling panel 2026-11-30, Fable F6): the register
    # read alike at the jaws square to item 2's line, its remedy the same.
    assert sheet.CROSS_CHECK_STEP == sheet.THROW_CHECK_STEP + 2
    cross = _step(sheet.CROSS_CHECK_STEP)
    assert cross.startswith("CHECK: ") and fixture.REGISTER_TIR_TEXT in cross
    assert fixture.AXIS_LATERAL == fixture.REGISTER_OFFSET
    assert _step(sheet.CROSS_CHECK_STEP + 1).endswith(
        f"REPEAT FROM STEP {sheet.THROW_ZERO_STEP}."
    )
    assert "REWORK" not in sheet.ASSEMBLY_STEPS
    assert "FIRST CAM" not in sheet.ASSEMBLY_STEPS
    # Each gear: clean, slide on, check; turn onto the pin, fit item 5, tighten,
    # check, run, then take the gear off and go back for the next (#3974).
    gear_steps = sheet.STEPS[sheet.FIRST_GEAR_STEP - 1 :]
    assert sheet.FIRST_GEAR_STEP == sheet.CROSS_CHECK_STEP + 2
    assert gear_steps[0].startswith("BRUSH CHIPS")
    assert gear_steps[1].startswith("SLIDE THE GEAR")
    assert gear_steps[2].startswith("CHECK: ")
    turning = [i for i, s in enumerate(gear_steps) if "TURN THE GEAR CLOCKWISE" in s]
    tighten = [i for i, step in enumerate(gear_steps) if "TIGHTEN" in step]
    assert fixture.CUT_TURNS_GEAR_CLOCKWISE
    assert turning == [3] and "TOP VIEW" in gear_steps[3] and tighten == [5]
    assert gear_steps[4].startswith("FIT ITEM 5 THROUGH ITEM 4")
    assert "SNUG BY HAND" in gear_steps[5] and "BY ITS SHORT ARM" in gear_steps[5]
    assert "TORQUE" not in sheet.ASSEMBLY_STEPS and "FIRMLY" not in sheet.ASSEMBLY_STEPS
    assert gear_steps[6] == "CHECK: THE GEAR DOES NOT TURN COUNTER-CLOCKWISE BY HAND."
    assert gear_steps[7].startswith("TURN THE CAM, SPINDLE FORWARD ONLY")
    assert gear_steps[8] == "REMOVE ITEM 5, ITEM 4 AND THE GEAR."
    assert gear_steps[9] == f"REPEAT FROM STEP {sheet.FIRST_GEAR_STEP} FOR THE NEXT GEAR."
    assert len(sheet.STEPS) == 34


def test_the_throw_window_keeps_every_gear_inside_its_print() -> None:
    # The stack is twice the printed .3402 in blocks the shop's 81-piece
    # inch set holds, so the throw is set, not cut to a number.
    blocks = fixture.THROW_STACK_BLOCKS_IN
    assert sum(blocks) * 25.4 == pytest.approx(2.0 * fixture.STUB_OFFSET)
    in_set = (
        [round(0.1001 + 0.0001 * i, 4) for i in range(9)]
        + [round(0.101 + 0.001 * i, 4) for i in range(49)]
        + [round(0.050 + 0.050 * i, 4) for i in range(19)]
        + [1.0, 2.0, 3.0, 4.0]
    )
    assert len(in_set) == 81 and len(set(blocks)) == len(blocks)
    assert all(round(block, 4) in in_set for block in blocks)
    shop = _shop_equipment.load()
    assert shop["gauges"]["gauge-blocks-mitutoyo"]["kind"] == "gauge_block_set"
    dti = _process_plans.load_shop()["gauges"]["dti"]
    assert fixture.THROW_INDICATOR_DIVISION == pytest.approx(dti["resolution_mm"])
    # The check reads inside the test indicator's range, at its zero.
    assert fixture.THROW_GAP_ERROR_MAX < (dti["range_mm"][1] - dti["range_mm"][0]) / 2.0
    # Every term of the gap is charged; half of it and the bore float land
    # on the throw, worst case, inside the print.
    terms = fixture.THROW_GAP_TERMS
    assert set(terms) == {"band", "reading", "turn-back", "stack"}
    assert all(value > 0.0 for value in terms.values())
    assert terms["band"] == fixture.THROW_READING_BAND
    assert terms["reading"] >= fixture.THROW_INDICATOR_DIVISION
    assert fixture.THROW_SET_MAX_MM >= sum(terms.values()) / 2.0
    assert fixture.THROW_ERROR_MAX_MM == pytest.approx(
        fixture.THROW_SET_MAX_MM + fixture.BORE_FLOAT
    )
    assert fixture.THROW_ERROR_MAX_MM <= fixture.THROW_TOLERANCE
    assert fixture.REGISTER_TIR_TEXT == ".0005"
    assert fixture.REGISTER_OFFSET == fixture.REGISTER_TIR / 2.0


def test_only_the_stub_press_the_screw_thread_and_the_head_seat_may_overlap() -> None:
    # The TL-02 clock pin's shank is modelled at its ream's size: it touches
    # item 1 and needs no allowance. The screw head's line-to-line seat on
    # the TL-03 washer reads as a sub-micron sliver, bounded to it.
    pairs = {
        frozenset(name.rsplit("-", 1)[0] for name in pair): limit
        for pair, limit in interference.ALLOWED_PAIRS.items()
    }
    screw = "dt-cylinder-gear-tl-vn-cam-clamp-screw"
    seat = frozenset({screw, "dt-cylinder-gear-tl-cam-clamp-washer"})
    assert set(pairs) == {
        frozenset(
            {"dt-cylinder-gear-tl-vn-cam-stub", "dt-cylinder-gear-tl-cam-fixture"}
        ),
        frozenset({screw, "dt-cylinder-gear-tl-vn-cam-stub"}),
        seat,
    }
    assert pairs[seat] < 0.01
    for pin, hole, length in (interference.STUB_PRESS, interference.SCREW_THREAD):
        assert pin > hole and length > 0.0
    assert all(limit > 0.0 for limit in interference.ALLOWED_PAIRS.values())


def test_every_step_is_at_most_three_printed_lines() -> None:
    steps: list[list[str]] = []
    for line in sheet.ASSEMBLY_STEPS.splitlines()[1:]:
        if re.match(r"^\d+\. ", line):
            steps.append([line])
        else:
            steps[-1].append(line)
    assert len(steps) == len(sheet.STEPS) and all(len(step) <= 3 for step in steps)


def test_the_sheet_states_the_engagement_value_only() -> None:
    # The value only: the reviewer objected to pointing at rule 18's floor.
    assert fixture.SCREW_ENGAGEMENT_TEXT in sheet.ASSEMBLY_STEPS
    assert "1.5D" not in sheet.ASSEMBLY_STEPS
    # The exception names the step that prints the engagement.
    engage = next(
        number
        for number, step in enumerate(sheet.STEPS, start=1)
        if fixture.SCREW_ENGAGEMENT_TEXT in step
    )
    assert engage == sheet.ENGAGE_STEP == sheet.FIRST_GEAR_STEP + 4 == 29


def test_the_short_screw_engagement_is_a_delegated_minor_rule_18_exception() -> None:
    from _paths import CAD_ROOT
    from machinist_exceptions import load_exceptions

    name = "dt_cylinder_gear_tl_cam_turning_assembly"
    entries = {
        entry.id: entry
        for entry in load_exceptions(CAD_ROOT / "config", name, "assembly")
    }
    entry = entries["RV-01"]
    assert entry.kind == "minor"
    assert "rule 18" in entry.finding
    assert f"fitting step {sheet.ENGAGE_STEP}: " in entry.where
    assert _step(sheet.ENGAGE_STEP).rstrip(".") in entry.where
    assert fixture.SCREW_ENGAGEMENT_TEXT in entry.where
    assert f"step {sheet.ENGAGE_STEP} prints the least full thread" in entry.reason
    assert ".13-.20" in entry.finding and "0.68D-1.04D" in entry.finding
    assert entry.reason.startswith(
        "Delegated ruling 2026-11-14 (Main), pending owner confirmation"
    )
    assert "DT-07" in entry.reason and "1.39D" in entry.reason
    assert "owner ruling 2026-11-09" in entry.reason
    assert "only holds a brass gear against a light finishing cut" in entry.reason
    for link in (
        "https://github.com/pedropaulovc/harmonic-analyzer/issues/2144",
        "https://github.com/pedropaulovc/harmonic-analyzer/issues/2356#issuecomment-6888052094",
    ):
        assert link in entry.reason
    assert "6843970923" not in entry.reason


def test_the_necessity_register_cites_the_steps_as_numbered() -> None:
    import yaml
    from _paths import CAD_ROOT

    path = CAD_ROOT / "config" / "necessity" / f"{sheet.ARTIFACT_STEM}.yaml"
    features = {
        entry["id"]: entry["feature"]
        for entry in yaml.safe_load(path.read_text(encoding="utf-8"))["necessity"]
    }
    assert features["N-01"].startswith(
        f"sheet 2 steps {sheet.THROW_ZERO_STEP}-{sheet.THROW_CHECK_STEP + 1} and "
    )
    assert features["N-02"].startswith(
        f"sheet 1 step {sheet.REGISTER_STEP}, sheet 2 step {sheet.CROSS_CHECK_STEP} "
        "and setting table: "
    )
    assert features["N-03"].startswith(
        f"sheet 1 step {sheet.PIN_STAND_STEP} and sheet 2 setting table: "
    )
    assert features["N-04"].startswith(
        f"sheet 1 steps {sheet.PIN_BOND_STEP}-{sheet.PIN_BOND_STEP + 8}: "
    )


def test_the_top_view_carries_no_part_dimensions() -> None:
    # The throw and pin station are item 1's geometry, printed on its sheet;
    # the throw is set on item 2 by indicator (run 20261113T204849556Z).
    for name in ("REFERENCE_DIMENSIONS", "REFERENCE_PLACES", "_reference_dimensions"):
        assert not hasattr(sheet, name), name


def test_exploded_view_stacks_in_fitting_order_and_labels_stay_inside() -> None:
    assert sheet.GEAR_Y0 > fixture.THICKNESS + fixture.STUB_STAND
    assert sheet.WASHER_Y0 > sheet.GEAR_TOP
    assert sheet.SCREW_TIP_Y > sheet.WASHER_TOP
    lines = sheet.exploded_lines()
    assert set(lines) == {"phantom", "item", "axis"}
    for group in lines.values():
        for start, end in group.values():
            assert start != end
    tips = {text: (0.200, 0.100 + 0.010 * i) for i, text in enumerate(sheet.LABEL_TIPS)}
    positions = sheet.exploded_label_positions(tips)
    boxes = sheet.label_boxes(positions)
    ordered = sorted(
        (box for text, box in boxes.items() if text != sheet.EXPLODED_CAPTION),
        key=lambda box: -box[3],
    )
    for upper, lower in zip(ordered, ordered[1:]):
        assert lower[3] <= upper[1]

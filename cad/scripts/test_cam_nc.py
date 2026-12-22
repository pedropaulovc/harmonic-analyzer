"""CAM driver, recipe frame, posted-G-code checks and cycle times, without
FreeCAD (the end-to-end post through FreeCAD is ``test_cam_nc_freecad.py``).

The G-code cases are the errors CAM produced with valid-looking toolpaths
while the base-bar programs were first written (2026-11-16): a spot drill
measured from the counterbore floor, a feed height below the stock top, a slot
cut from the outside, and an oversized radial step; and the speed losses the
FreeCAD cutover removed: feed moves through the air above the stock, one-way
edge passes with full-length returns, one-way facing.
"""

from __future__ import annotations

import math
import re
import tomllib
from pathlib import Path

import pytest

import _cam_fixtures
import _cam_programs
import _gcode
import cam_nc


def _program(tmp_path: Path, text: str) -> _gcode.Program:
    path = tmp_path / "p.nc"
    path.write_text(text, encoding="utf-8")
    return _gcode.read_program(path)


def _inches(text: str) -> str:
    """``text``, written in millimetres, as the post writes it: G20 first,
    then every line in inches."""
    return "G20\n" + "".join(_gcode.to_inches(line) + "\n" for line in text.splitlines())


def test_inch_words_are_read_in_millimetres_under_g20(tmp_path):
    program = _program(tmp_path, "G20\nG0 X1.0000 Y-0.5000 Z0.2000\nG1 Z-0.1000 F10.0000\nG2 X1.5000 Y0 I0.2500 J0.2500\n")
    first, plunge, arc = program.moves
    assert first.end == pytest.approx((25.4, -12.7, 5.08))
    assert plunge.end[2] == pytest.approx(-2.54) and plunge.feed == pytest.approx(254.0)
    assert arc.centre == pytest.approx((31.75, -6.35, -2.54))
    assert program.units == ((1, 20),)
    # G21 switches back: the words on its own line and after are millimetres.
    switched = _program(tmp_path, "G20\nG0 X1 Y1 Z1\nG21 G0 X10\n")
    assert switched.moves[-1].end == pytest.approx((10.0, 25.4, 25.4))
    probe = _program(tmp_path, "G20\nG38.2 X1.0000 F2.0000\nG10 L20 P1 X-0.1000\n")
    assert dict(probe.probes[1].axes) == {"X": pytest.approx(-2.54)}
    with pytest.raises(ValueError, match="G20 and G21"):
        _program(tmp_path, "G20 G21\n")


def test_a_recipes_millimetre_line_is_written_in_inches():
    assert _gcode.to_inches("G0 X25.400 Y-41.910") == "G0 X1.0000 Y-1.6500"
    assert _gcode.to_inches("G1 Z-0.001 F254.000") == "G1 Z0.0000 F10.0000"
    assert _gcode.to_inches("G2 X12.7 Y0 I-6.35 J0") == "G2 X0.5000 Y0.0000 I-0.2500 J0.0000"
    # G10's L and P, probing's G38.2, spindle, tool and M words are not lengths.
    assert _gcode.to_inches("G10 L20 P1 Z0.051") == "G10 L20 P1 Z0.0020"
    assert _gcode.to_inches("G38.2 Z-5 F50") == "G38.2 Z-0.1969 F1.9685"
    assert _gcode.to_inches("M6 T6 S2450") == "M6 T6 S2450"
    # Comments and a CNCjs %msg line are text, written as they are.
    assert _gcode.to_inches("G53 G0 Z0.000 (Z 25.4 X10)") == "G53 G0 Z0.0000 (Z 25.4 X10)"
    # The controller reads a lower-case or signed word as the same word.
    assert _gcode.to_inches("g1 z+25.4 f254") == "g1 Z1.0000 F10.0000"
    assert _gcode.to_inches("%msg PAUSE: X 25.4") == "%msg PAUSE: X 25.4"


def test_every_program_runs_in_inches(tmp_path):
    assert _gcode.check_inches(_program(tmp_path, "G17 G90\nG20\nG54\nG0 X0 Y0 Z1\n")) == []
    metric = _program(tmp_path, "G17 G90\nG21\nG54\nG0 X0 Y0 Z1\n")
    assert [f.detail for f in _gcode.check_inches(metric)] == ["line 2: G21 (millimetres)", "no G20"]
    switched = _program(tmp_path, "G20\nG0 X0 Y0 Z1\nG21\nG0 Z2\n")
    assert [f.detail for f in _gcode.check_inches(switched)] == ["line 3: G21 (millimetres)"]
    late = _program(tmp_path, "G53 G0 Z0\nG20\nG0 X0 Y0 Z1\n")
    assert [f.detail for f in _gcode.check_inches(late)] == ["no G20 before line 1, its first length, feed or machine move"]
    # A move naming one axis runs before G20 just the same.
    one_axis = _program(tmp_path, "G0 Z1.0000\nG20\nG0 X1.0000 Y1.0000\n")
    assert [f.detail for f in _gcode.check_inches(one_axis)] == ["no G20 before line 1, its first length, feed or machine move"]
    # So does a modal feed: read in mm/min before G20.
    feed = _program(tmp_path, "F5.0\nG20\nG1 X1 Y0 Z0\n")
    assert [f.detail for f in _gcode.check_inches(feed)] == ["no G20 before line 1, its first length, feed or machine move"]
    # verify holds every file its expectations name to it.
    (tmp_path / "A1.nc").write_text("G21\nG0 X0 Y0 Z12\nG1 Z1 F100\n", encoding="utf-8")
    found = cam_nc.verify([("A1", "depth", {"z_min": 1.0})], tmp_path, known={})
    assert [(f.program, f.check) for f in found] == [("A1.nc", "inches"), ("A1.nc", "inches")]


def test_a_tool_number_names_one_haas_sku(tmp_path):
    repeated = _program(
        tmp_path,
        "(T1 1/8 END MILL Haas 03-0060)\nG20\n%msg T1 Haas Tooling 03-0060\nM6 T1\n",
    )
    assert _gcode.check_tool_identifiers(repeated) == []

    # Distinct T numbers may carry distinct Haas SKUs (including SKU-before-T clauses).
    distinct = _program(
        tmp_path,
        "(T1 Haas 03-0060; T2 Haas 12-3456)\nG20\n%msg TOOL CHANGE: T2 Haas Tooling 12-3456\nM6 T2\n",
    )
    assert _gcode.check_tool_identifiers(distinct) == []
    sku_first = _program(
        tmp_path,
        "(T1 Haas 03-0060)\n(Haas 03-0060 for T1; Haas 03-0062 for T2)\nG20\n",
    )
    assert _gcode.check_tool_identifiers(sku_first) == []
    # Non-tool tokens like "T 1/2" or zero-padded "T024" do not steal T1's SKU.
    non_tool_tokens = _program(
        tmp_path,
        "(T1 1/2 in end mill, Haas 03-0060)\n%msg T1 T 1/2 op T024 Haas 03-0060\nG20\n",
    )
    assert _gcode.check_tool_identifiers(non_tool_tokens) == []

    conflicting = _program(
        tmp_path,
        "(T1 1/8 END MILL Haas 03-0060)\nG20\n%msg T1 Haas Tooling 03-0062\nM6 T1\n",
    )
    assert [f.detail for f in _gcode.check_tool_identifiers(conflicting)] == [
        "T1 names conflicting Haas SKUs: 03-0060 (lines 1), 03-0062 (lines 3)"
    ]

    # Non-0x catalog prefixes (e.g. 12-3456) and same-line conflicts are caught too.
    non_zero_prefix = _program(
        tmp_path,
        "(T2 end mill Haas 12-3456)\nG20\n(T2 end mill Haas 12-3457)\n",
    )
    assert [f.detail for f in _gcode.check_tool_identifiers(non_zero_prefix)] == [
        "T2 names conflicting Haas SKUs: 12-3456 (lines 1), 12-3457 (lines 3)"
    ]
    same_line = _program(tmp_path, "(T1 Haas 03-0060 / Haas 03-0062)\nG20\n")
    assert [f.detail for f in _gcode.check_tool_identifiers(same_line)] == [
        "T1 names conflicting Haas SKUs: 03-0060 (lines 1), 03-0062 (lines 1)"
    ]


def test_tool_label_consistency_covers_sku_free_recipes(tmp_path):
    # Live SKU-free recipes (including comma-containing tool names and manual sections).
    clean_live = _program(
        tmp_path,
        "\n".join([
            "(T1 D=0.5000 .014 screw-slotting saw, 2-3/4 in)",
            "(T6 Fisher spring tap guide)",
            "G20",
            "%msg TOOL CHANGE: T1 .014 screw-slotting saw, 2-3/4 in, SET SPINDLE TO 1200 RPM",
            "M6 T1",
            "%msg TOOL CHANGE: T6 Fisher spring tap guide, SPINDLE STAYS OFF. NEXT: 4-40 TAP",
            "M6 T6",
        ]) + "\n",
    )
    assert _gcode.check_tool_identifiers(clean_live) == []

    # FreeCAD's numeric-suffixed tc.Label leak on a SKU-free recipe is caught.
    suffixed = _program(
        tmp_path,
        "\n".join([
            "(T1 D=0.5000 1/2 in carbide end mill)",
            "G20",
            "%msg TOOL CHANGE: T1 1/2 in carbide end mill, SET SPINDLE TO 2400 RPM",
            "M6 T1",
            "(T1 1/2 in carbide end mill001)",
        ]) + "\n",
    )
    assert [f.detail for f in _gcode.check_tool_identifiers(suffixed)] == [
        "T1 names conflicting tool labels: '1/2 in carbide end mill' (lines 1,3), '1/2 in carbide end mill001' (lines 5)"
    ]

    # Header vs %msg TOOL CHANGE mismatch on a SKU-free recipe is caught.
    mismatched_msg = _program(
        tmp_path,
        "\n".join([
            "(T1 D=0.5000 1/2 in carbide end mill)",
            "G20",
            "%msg TOOL CHANGE: T1 1/4 in carbide end mill, SET SPINDLE TO 2400 RPM",
            "M6 T1",
        ]) + "\n",
    )
    assert [f.detail for f in _gcode.check_tool_identifiers(mismatched_msg)] == [
        "T1 names conflicting tool labels: '1/2 in carbide end mill' (lines 1), '1/4 in carbide end mill' (lines 3)"
    ]

    # Leaked FreeCAD suppressed tool-change comments are caught even without a label drift.
    suppressed = _program(
        tmp_path,
        "(T1 D=0.5000 1/2 in carbide end mill)\nG20\n(Tool change suppressed: M6 T1)\n",
    )
    assert [f.detail for f in _gcode.check_tool_identifiers(suppressed)] == [
        "leaked FreeCAD suppressed tool-change comment (lines 3)"
    ]


def test_released_v56_conflicting_post_comment_sku_is_rejected(tmp_path):
    """Regression for #4536: the nine v56 single-section files (represented by
    sm-summing-lever-03-side-a-rough.nc) named T1 as Haas 03-0060 on lines 3
    and 10, then leaked FreeCAD's suppressed tool-change block and
    auto-incremented tc.Label comment as Haas 03-0062 on line 14."""
    v56_conflicting = "\n".join([
        "(sm-summing-lever-03-side-a-rough)",
        "(MHA-SM-03 summing lever)",
        "(T1 D=0.5000 1/2 in carbide end mill, Haas 03-0060)",
        "(Begin preamble)",
        "G17 G90",
        "G20",
        "G54",
        "M5",
        "%wait",
        "%msg TOOL CHANGE: T1 1/2 in carbide end mill, Haas 03-0060, SET SPINDLE TO 2400 RPM",
        "M6 T1",
        "G17 G20 G90 G94 G54",
        "(Tool change suppressed: M6 T1)",
        "(T1 1/2 in carbide end mill, Haas 03-0062)",
        "(Tool change suppressed: M6 T1)",
        "M3 S2400",
        "G0 X0.0000 Y0.0000",
        "G0 Z0.2000",
        "G1 Z-0.1000 F4.0000",
        "G0 Z0.2000",
        "(Begin postamble)",
        "M5",
        "G17 G90",
        "M2",
    ]) + "\n"
    nc_path = tmp_path / "sm-summing-lever-03-side-a-rough.nc"
    nc_path.write_text(v56_conflicting, encoding="utf-8")
    expected_suppressed = "leaked FreeCAD suppressed tool-change comment (lines 13,15)"
    expected_sku = "T1 names conflicting Haas SKUs: 03-0060 (lines 3,10), 03-0062 (lines 14)"
    assert [f.detail for f in _gcode.check_tool_identifiers(_gcode.read_program(nc_path))] == [
        expected_suppressed,
        expected_sku,
    ]
    verified = cam_nc.verify(
        [("sm-summing-lever-03-side-a-rough", "depth", {"z_min": -2.54})],
        tmp_path,
        known={},
    )
    assert [(f.program, f.check, f.detail) for f in verified] == [
        ("sm-summing-lever-03-side-a-rough.nc", "tool_identifiers", expected_suppressed),
        ("sm-summing-lever-03-side-a-rough.nc", "tool_identifiers", expected_sku),
    ]

    # Removing FreeCAD's suppressed tool-change block leaves one unambiguous SKU.
    clean = "\n".join(
        line for line in v56_conflicting.splitlines()
        if "Tool change suppressed" not in line and "03-0062" not in line
    ) + "\n"
    nc_path.write_text(clean, encoding="utf-8")
    assert _gcode.check_tool_identifiers(_gcode.read_program(nc_path)) == []
    assert cam_nc.verify(
        [("sm-summing-lever-03-side-a-rough", "depth", {"z_min": -2.54})],
        tmp_path,
        known={},
    ) == []


def test_a_printed_coordinate_equals_the_posted_one_it_names(tmp_path):
    # dt_pinion_arbor's cross hole: the plan's 9.3256 prints X.3671, the
    # recipe posts the CAD's 9.325615 as X.3672.
    plan = tmp_path / "plan.toml"
    plan.write_text(
        '[parameters]\ncross_x_mm = 9.3256\ntip_mm = -18.722\nfar_mm = 30.0\nskim_mm = 0.0254\ny_mm = 5.08\n'
        '[[setups]]\ninstruction = "MDI G0 X{{process.cross_x_mm:in.4dot}} Y0, G1 Z{{process.tip_mm:in.4dot}}; '
        'the clamp at X{{process.far_mm:in.4dot}}; skim to Z+{{process.skim_mm:in.4f}}; '
        'the edge at Y+{{process.y_mm:in.4f}}."\n',
        encoding="utf-8",
    )
    diagram = tmp_path / "a.svg"
    diagram.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text>drill at X {{process.cross_x_mm:in.4dot}}</text></svg>', encoding="utf-8"
    )
    # Machine-coordinate moves and %msg lines are not the part's coordinates:
    # Z.0010 is near neither the G53 Z0 nor the message's Z.0012.
    (tmp_path / "A1.nc").write_text(
        "G20\nG0 X0.3665 Y0.2001 Z0.2000\nG0 X0.3672\nG1 Z-0.7371 F2.0000\n%msg Z0.0012 below\nG53 G0 Z0.0000\n",
        encoding="utf-8",
    )
    found = cam_nc.printed_coordinate_findings(plan, [diagram], tmp_path)
    # The closest posted coordinate is named.
    assert [f.detail for f in found] == [
        "X{{process.cross_x_mm:in.4dot}} prints X0.3671; the posted files have X0.3672",
        "Y+{{process.y_mm:in.4f}} prints Y0.2000; the posted files have Y0.2001",
        "X {{process.cross_x_mm:in.4dot}} prints X0.3671; the posted files have X0.3672",
    ]
    # Equal at four places, or no posted coordinate near it: nothing to say.
    plan.write_text(
        plan.read_text(encoding="utf-8").replace("9.3256", "9.325615").replace("5.08", "5.0825"), encoding="utf-8"
    )
    assert cam_nc.printed_coordinate_findings(plan, [diagram], tmp_path) == []


def test_a_family_plan_prints_each_part_s_own_coordinate(tmp_path):
    # The front's own z_mm prints Z.1000 against the posted Z.1001; the back
    # reads the plan's 1.0 (Z.0394, posted as such).
    plan = tmp_path / "plan.toml"
    plan.write_text(
        '[parameters]\nz_mm = 1.0\n'
        '[[parts]]\nid = "front"\n[parts.parameters]\nz_mm = 2.54\n'
        '[[parts]]\nid = "back"\n'
        '[[setups]]\ninstruction = "drill to Z{{process.z_mm:in.4dot}}"\n',
        encoding="utf-8",
    )
    (tmp_path / "A1.nc").write_text("G20\nG1 Z0.1001 F2.0000\nG1 Z0.0394\n", encoding="utf-8")
    assert [f.detail for f in cam_nc.printed_coordinate_findings(plan, [], tmp_path)] == [
        "Z{{process.z_mm:in.4dot}} prints Z0.1000; the posted files have Z0.1001",
    ]


def test_silent_freecad_output_is_a_failure(tmp_path):
    # freecadcmd exits 0 even when its script raised: only the result file counts.
    result = tmp_path / cam_nc.RESULT_NAME
    with pytest.raises(cam_nc.FreeCadError):
        cam_nc.parse_result(result)
    result.write_text("{\"error\": \"Traceback: boom\"}", encoding="utf-8")
    with pytest.raises(cam_nc.FreeCadError, match="boom"):
        cam_nc.parse_result(result)
    result.write_text("{\"files\": []}", encoding="utf-8")
    assert cam_nc.parse_result(result) == {"files": []}


# A two-tool program as the runtime joins it: T2 cuts, then M6 T3 and T3 cuts.
_TWO_TOOLS = (
    "G17 G90\nG20\nG54\nM3 S2000\nG0 X1.0000 Y0.5000\nG0 Z0.1000\nG1 Z-0.0500 F2.0000\nG1 X2.0000 F8.0000\n"
    "G0 Z0.5000\nM5\n{wait}%msg TOOL CHANGE: T3 drill, SET SPINDLE TO 1200 RPM\nM6 T3\n{resume}M3 S1200\n"
    "{xy}G0 Z0.3000\nG0 X1.5000 Y0.2500\nG0 Z0.1000\nG1 Z-0.2000 F1.5000\nG0 Z0.5000\nM5\nM2\n"
)
# As v55 and earlier posted it: no %wait (that comes last, wait_before_stops), no resume.
_OLD = _TWO_TOOLS.format(wait="", resume="", xy="")
_RESUMED = _TWO_TOOLS.format(wait="", resume=f"{_gcode.RESUME_LINE}\n", xy="G0 X1.5000 Y0.2500\n")
_POSTED = _TWO_TOOLS.format(wait=f"{_gcode.WAIT_LINE}\n", resume=f"{_gcode.RESUME_LINE}\n", xy="G0 X1.5000 Y0.2500\n")
# What the operator's tool-change macros leave at the M6 pause
# (cncjs-whb04b6-el400-integration PR #38): millimetres, no tool length
# offset, the head parked at machine Z -5 over the setter, F30.
_MACROS = "G21 G94 G90 G49\nG53 G0 Z-5\nG53 G0 X-531.006 Y-150.781\nG1 F30\n"


def _after_macros(text: str) -> str:
    return text.replace("M6 T3\n", "M6 T3\n" + _MACROS)


def test_a_section_resumes_in_inches_after_the_tool_change_macros(tmp_path):
    # Run as posted and with the macros' state at the M6: the second tool
    # cuts the same moves only when its section restates the modal words.
    resumed = [m.end for m in _program(tmp_path, _RESUMED).cutting]
    assert [m.end for m in _program(tmp_path, _after_macros(_RESUMED)).cutting] == resumed
    old = [m.end for m in _program(tmp_path, _after_macros(_OLD)).cutting]
    assert old[2:] != resumed[2:]  # the old file's T3 moves read in millimetres
    assert old[2] == pytest.approx((1.5, 0.25, -0.2))


_Z_FIRST = "line 12: M6 T3: a Z move before X and Y are both positioned from the parked head"
_UNSTATED = "line 12: M6 T3: G17 G20 G54 G90 G94 not restated before its first move (the tool-change macros leave G21 G94 G90 G49)"
_UNFED = "line 12: M6 T3: no F word in inches before its first feed (the macros leave F30)"


def test_the_tool_change_check_needs_the_resume(tmp_path):
    assert _gcode.check_tool_changes(_program(tmp_path, _RESUMED), 0.0, [3]) == []
    # The old file's F words come under the macros' G21: millimetres a minute.
    details = [f.detail for f in _gcode.check_tool_changes(_program(tmp_path, _OLD), 0.0, [3])]
    assert details == [_UNSTATED, _Z_FIRST, _UNFED]
    unfed = _RESUMED.replace("G1 Z-0.2000 F1.5000", "G1 Z-0.2000")
    assert [f.detail for f in _gcode.check_tool_changes(_program(tmp_path, unfed), 0.0, [3])] == [_UNFED]


@pytest.mark.parametrize(
    ("old", "new", "detail"),
    [
        # A G53 retract first, then Z down with X and Y still over the setter.
        ("G0 X1.5000 Y0.2500\nG0 Z0.3000", "G53 G0 Z0.0000\nG0 Z0.3000\nG0 X1.5000 Y0.2500", _Z_FIRST),
        # One axis positioned, the other still at the setter.
        ("G0 X1.5000 Y0.2500\nG0 Z0.3000", "G0 Y0.2500\nG0 X1.5000 Z0.3000", _Z_FIRST),
        # A G10, an F or a bare G28 under the macros' G21 before the restatement.
        (f"M6 T3\n{_gcode.RESUME_LINE}", f"M6 T3\nG10 L20 P1 Z0.1000\n{_gcode.RESUME_LINE}", _UNSTATED),
        (f"M6 T3\n{_gcode.RESUME_LINE}", f"M6 T3\nF1.5000\n{_gcode.RESUME_LINE}", _UNSTATED),
        (f"M6 T3\n{_gcode.RESUME_LINE}", f"M6 T3\nG28\n{_gcode.RESUME_LINE}", _UNSTATED),
        # A bare move after the M6 runs in the macros' G1.
        ("G0 X1.5000 Y0.2500\nG0 Z0.3000", "X1.5000 Y0.2500\nG0 Z0.3000", "line 12: M6 T3: its first move names no motion (the macros leave G1 F30)"),
        # A probed axis stops where it trips: it is not positioned.
        ("G0 X1.5000 Y0.2500\nG0 Z0.3000", "G0 Y0.2500\nG38.2 X1.0000 F3.0\nG0 Z0.3000\nG0 X1.5000", _Z_FIRST),
        # A machine move naming X leaves X unknown again.
        ("G0 X1.5000 Y0.2500\nG0 Z0.3000", "G0 X1.5000 Y0.2500\nG53 G0 X0.0000\nG0 Z0.3000", _Z_FIRST),
        # A G53 move runs in the modal motion: the macros' G1.
        ("G0 X1.5000 Y0.2500\nG0 Z0.3000", "G53 Z0.0000\nG0 X1.5000 Y0.2500\nG0 Z0.3000", "line 12: M6 T3: its first move names no motion (the macros leave G1 F30)"),
        # A G53 feed move under the macros' F30.
        ("G0 X1.5000 Y0.2500\nG0 Z0.3000", "G53 G1 Z0.0000\nG0 X1.5000 Y0.2500\nG0 Z0.3000", "line 12: M6 T3: no F word in inches before its first feed (the macros leave F30)"),
    ],
)
def test_the_resume_check_follows_the_section_past_its_first_line(tmp_path, old, new, detail):
    assert _RESUMED.count(old) == 1
    found = [f.detail for f in _gcode.check_tool_change_resume(_program(tmp_path, _RESUMED.replace(old, new)))]
    assert detail in found


@pytest.mark.parametrize(
    ("body", "resumed"),
    [
        # Z first: the first later X and Y.
        (["M3 S1200", "G0 Z0.3000", "G0 X1.5000 Y0.2500", "G1 Z-0.2000 F1.5000"],
         ["M3 S1200", "G0 X1.5000 Y0.2500", "G0 Z0.3000", "G0 X1.5000 Y0.2500", "G1 Z-0.2000 F1.5000"]),
        # X and Y on separate later lines.
        (["G0 Z0.3000", "G0 X1.5000", "G0 Y0.2500"], ["G0 X1.5000 Y0.2500", "G0 Z0.3000", "G0 X1.5000", "G0 Y0.2500"]),
        # One axis already positioned keeps its place; the other from a later line.
        (["G0 Y0.2500", "G0 X1.5000 Z0.3000"], ["G0 Y0.2500", "G0 X1.5000 Y0.2500", "G0 X1.5000 Z0.3000"]),
        # A G53 retract, a G10 and a probe move are no targets and no Z move.
        (["G53 G0 Z0.0000", "G10 L20 P1 X0.0000 Y0.0000", "G0 Z0.3000", "G38.2 X0.5000 Y0.5000 F3.0", "G0 X1.0000 Y2.0000"],
         ["G53 G0 Z0.0000", "G10 L20 P1 X0.0000 Y0.0000", "G0 X1.0000 Y2.0000", "G0 Z0.3000",
          "G38.2 X0.5000 Y0.5000 F3.0", "G0 X1.0000 Y2.0000"]),
        # A probed axis stops where it trips: X comes from the later move.
        (["G0 Y0.2500", "G38.2 X1.0000 F3.0", "G0 Z0.3000", "G0 X1.5000"],
         ["G0 Y0.2500", "G38.2 X1.0000 F3.0", "G0 X1.5000 Y0.2500", "G0 Z0.3000", "G0 X1.5000"]),
        # A bare Z move keeps the section's G1 after the inserted G0.
        (["G1 Y0.2500 F5.0000", "Z-0.2000", "X1.5000"],
         ["G1 Y0.2500 F5.0000", "G0 X1.5000 Y0.2500", "G1 Z-0.2000", "X1.5000"]),
        # A machine move after X and Y unpositions X again before the Z move.
        (["G0 X1.5000 Y0.2500", "G53 G0 X0.0000", "G0 Z0.3000", "G0 X1.5000"],
         ["G0 X1.5000 Y0.2500", "G53 G0 X0.0000", "G0 X1.5000 Y0.2500", "G0 Z0.3000", "G0 X1.5000"]),
        # A bare Z move with no motion of the section's own: left to the check.
        (["F5.0000", "Z-0.2000", "X1.5000 Y0.2500"], ["F5.0000", "Z-0.2000", "X1.5000 Y0.2500"]),
    ],
)
def test_a_resumed_section_moves_x_and_y_before_z(body, resumed):
    assert _gcode.resume_after_tool_changes(["M5", "M6 T3", *body]) == ["M5", "M6 T3", _gcode.RESUME_LINE, *resumed]


def test_a_resumed_section_already_over_the_work_is_left_as_posted():
    body = ["M3 S1200", "G0 X1.5000 Y0.2500", "G0 Z0.3000", "G1 Z-0.2000 F1.5000"]
    assert _gcode.resume_after_tool_changes(["M6 T3", *body]) == ["M6 T3", _gcode.RESUME_LINE, *body]


def test_verify_holds_every_m6_to_the_resume(tmp_path):
    # A file whose recipe declares no tool_changes check still resumes right.
    (tmp_path / "p.nc").write_text(_OLD, encoding="utf-8")
    found = cam_nc.verify([("p", "spindle", {"rpm": [2000, 1200]})], tmp_path)
    assert [f.detail for f in found] == [_UNWAITED, _UNSTATED, _Z_FIRST, _UNFED]
    (tmp_path / "p.nc").write_text(_POSTED, encoding="utf-8")
    assert cam_nc.verify([("p", "spindle", {"rpm": [2000, 1200]}), ("p", "tool_changes", {"z_top": 0.0, "tools": [3]})], tmp_path) == []


_UNWAITED = "line 12: M6 without a %wait before it (CNCjs would pause while the moves before it still run)"


def test_the_post_waits_for_the_machine_before_each_stop():
    # CNCjs pauses at an M0/M6 when it queues the line, a planner's worth of
    # moves early; %wait (ahead of the stop's %msg, which it would otherwise
    # take as its own banner) holds the stream until the machine has stopped.
    lines = ["G1 X1 F5", "M5", "%msg TOOL CHANGE: T3", "M6 T3", "G1 X2", "%msg PAUSE: FLIP", "M0", "G1 X3", "M0"]
    waited = _gcode.wait_before_stops(lines)
    assert waited == [
        "G1 X1 F5", "M5", "%wait", "%msg TOOL CHANGE: T3", "M6 T3",
        "G1 X2", "%wait", "%msg PAUSE: FLIP", "M0", "G1 X3", "%wait", "M0",
    ]
    assert _gcode.wait_before_stops(waited) == waited
    assert _gcode.prepare_for_sender(["M5", "%msg T3", "M6 T3"]) == ["M5", "%wait", "%msg T3", "M6 T3", _gcode.RESUME_LINE]
    # One %wait, first among the lines CNCjs sends nothing for: a %msg already
    # behind a %wait, or past a comment, still reaches the stop's banner.
    assert _gcode.wait_before_stops(["G0 Z1", "%msg PAUSE", "%wait", "M0"]) == ["G0 Z1", "%wait", "%msg PAUSE", "M0"]
    assert _gcode.wait_before_stops(["G0 Z1", "%msg PAUSE", "(note)", "M0"]) == ["G0 Z1", "%wait", "%msg PAUSE", "(note)", "M0"]
    posted = ["G0 Z1", "%wait", "(comment)", "%msg T3", "M6 T3"]
    assert _gcode.wait_before_stops(posted) == posted


def test_a_stop_counts_as_waited_only_with_no_line_sent_after_the_wait(tmp_path):
    program = _program(
        tmp_path,
        "G20\nG0 X0 Y0 Z1\n%wait\n(comment)\n%msg TOOL CHANGE: T3\nM6 T3\n"
        "G17 G20 G90 G94 G54\nG0 X1 Y1\n%wait\nG0 Z2\n%msg PAUSE\nM0\nM2\n",
    )
    assert [(s.kind, s.waited, s.comment) for s in program.stops] == [("M6", True, "TOOL CHANGE: T3"), ("M0", False, "PAUSE")]
    assert [f.detail for f in _gcode.check_stops_wait(program)] == [
        "line 12: M0 without a %wait before it (CNCjs would pause while the moves before it still run)"
    ]
    # A %msg before the %wait is the wait's own message: the stop shows none.
    taken = _program(tmp_path, "G20\nG0 X0 Y0 Z1\n%msg TOOL CHANGE: T3\n%wait\nM6 T3\n")
    assert [(s.waited, s.comment) for s in taken.stops] == [(True, None)]


def test_m0_stops_need_a_retract_and_an_operator_comment(tmp_path):
    good = "M3 S2250\nG0 X0 Y0 Z5\nG1 Z-1 F100\nG0 Z5\n(PAUSE: SET SPINDLE TO 1250 RPM, THEN CYCLE START)\nM0\nM3 S1250\nG1 Z-1\n"
    program = _program(tmp_path, good)
    assert _gcode.check_pauses(program, 0.0, 1) == []
    assert _gcode.check_spindle(program, [[2250, 1250]]) == []
    assert [f.check for f in _gcode.check_spindle(program, 2250)] == ["spindle"]
    low = good.replace("G0 Z5\n(PAUSE", "(PAUSE")
    assert any("not retracted" in f.detail for f in _gcode.check_pauses(_program(tmp_path, low), 0.0, 1))
    silent = good.replace("(PAUSE: SET SPINDLE TO 1250 RPM, THEN CYCLE START)\n", "")
    assert any("operator comment" in f.detail for f in _gcode.check_pauses(_program(tmp_path, silent), 0.0, 1))
    assert [f.detail for f in _gcode.check_pauses(program, 0.0, 0)] == ["1 M0 stops, expected 0"]
    # The speed changes at the stop with the spindle running: refused where the
    # operator's hands go to the bar or tool.
    assert any("spindle on" in f.detail for f in _gcode.check_pauses(program, 0.0, 1, spindle_off=True))
    assert [f.check for f in _gcode.check_pauses(program, 0.0, 1, at=[(9.0, 0.0)])] == ["pauses"]
    assert _gcode.check_pauses(program, 0.0, 1, at=[(0.0, 0.0)]) == []


def test_cncjs_msg_is_the_stop_comment_and_other_directives_are_refused(tmp_path):
    # CNCjs strips comments before sending and shows a %msg at the next M0.
    program = _program(tmp_path, "G0 X0 Y0 Z5\nM5\n%msg PAUSE: FLIP THE BAR, THEN CYCLE START\nM0\n")
    assert program.pauses[0].comment == "PAUSE: FLIP THE BAR, THEN CYCLE START"
    assert _gcode.check_pauses(program, 0.0, 1, spindle_off=True) == []
    with pytest.raises(ValueError, match="%msg and %wait"):
        _program(tmp_path, "G0 X0 Y0 Z5\n%_x=posx\n")


@pytest.mark.parametrize(
    "message",
    [
        "%msg PAUSE: SPINDLE STOPPED. BOTH WITNESS LINES UNBROKEN: CYCLE START",
        "%msg PAUSE: SPINDLE OFF. LENGTH CHECK: CYCLE START",
        "%msg TOOL CHANGE: T5 slitting saw, SPINDLE STOPPED",
        "%msg PAUSE: the spindle is off, try the tube",
        "(M5 STOPS THE SPINDLE)",
        "(spindle stops here)",
    ],
)
def test_a_message_crediting_the_controller_with_a_spindle_stop_is_refused(tmp_path, message):
    # cnc.toml NoSpindle: M5, M0, Feed Hold and Reset leave the spindle
    # turning (#4353); the builder reads %msg banners at the machine.
    (tmp_path / "p.nc").write_text(f"G20\nG0 X0 Y0 Z1\nM5\n%wait\n{message}\nM0\nM2\n", encoding="utf-8")
    assert [f.check for f in cam_nc.verify([("p", "inches", {})], tmp_path, known={})] == ["spindle_claim"]


@pytest.mark.parametrize(
    "message",
    [
        "%msg PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. BOTH WITNESS LINES ON THE SAW UNBROKEN: SPINDLE ON, CYCLE START",
        "%msg PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. TRY THE TUBE IN A2: CYCLE START, SPINDLE STILL OFF (T1 NEXT)",
        "%msg TOOL CHANGE: T6 Fisher spring tap guide, SPINDLE STAYS OFF. NEXT: 4-40 TAP IN CLAMP HOLE 1",
        "%msg PAUSE: SET SPINDLE TO 1250 RPM, THEN CYCLE START",
    ],
)
def test_switch_wording_passes_the_spindle_claim_check(tmp_path, message):
    (tmp_path / "p.nc").write_text(f"G20\nG0 X0 Y0 Z1\nM5\n%wait\n{message}\nM0\nM2\n", encoding="utf-8")
    assert cam_nc.verify([("p", "inches", {})], tmp_path, known={}) == []


def _stopped(tmp_path: Path, message: str) -> list[_gcode.Finding]:
    (tmp_path / "p.nc").write_text(f"G20\nG0 X0 Y0 Z1\nM5\n%wait\n%msg {message}\nM0\nM2\n", encoding="utf-8")
    return cam_nc.verify([("p", "inches", {})], tmp_path, known={})


@pytest.mark.parametrize(
    "message",
    [
        # ch_rocker_strap's flip on main: the blank turned over mid-file.
        "PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. UNCLAMP, TURN BLANK OVER END FOR END, RE-CLAMP 6 IN-LB, CYCLE START",
        # fr_harmonic_base's clamp move and sm_gooseneck's lag screws on main.
        "PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. MOVE THE TWO CLAMPS TO THE MIDDLE T-SLOT, TOES ON THE CUT SPAN: CYCLE START",
        "PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. A 1/4 X 1 IN LAG SCREW AND ITS WASHER THROUGH EACH STUD HOLE, CYCLE START",
    ],
)
def test_an_m0_asking_for_a_setup_change_is_refused(tmp_path, message):
    # A setup change is a file boundary (owner decision 2026-11-11): FluidNC
    # refuses jogs in the M0's Hold, and a rerun from the file's start (the
    # Feed Hold rule) would cut into the moved clamps, the screws, the
    # turned part.
    assert [f.check for f in _stopped(tmp_path, message)] == ["hands_on_stop"]


@pytest.mark.parametrize(
    "message",
    [
        "PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. LENGTH CHECK, THE CUTTER .005 OVER THE BARE SPOT BETWEEN CLAMP POCKETS"
        " 1 AND 2: THE .004 FEELER SLIDES UNDER IT, THE .006 DOES NOT. BOTH PASS: SPINDLE ON, CYCLE START",
        "PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. TRY THE MHA-FR-03 TUBE IN A2. SLIDES IN BY HAND, NO ROCK:"
        " RESET, NEXT FILE. TIGHT: SPINDLE ON, CYCLE START (THE NEXT CIRCLE)",
    ],
)
def test_a_look_only_m0_passes_the_hands_on_check(tmp_path, message):
    # The setup is as it was after the stop, so the file still reruns from
    # its start: a feeler under the stopped cutter (between the clamp
    # pockets, which do not move), a tube tried and taken out again.
    assert _stopped(tmp_path, message) == []


def test_tool_changes_split_the_program_into_tool_sections(tmp_path):
    # T2 loaded before the file runs; M6 T1 and M6 T3 each start a section.
    text = _inches(
        "M3 S2500\nG0 X0 Y0 Z20\nG1 Z10 F100\nG1 X50\nG0 Z20\n"
        f"M5\n(TOOL CHANGE: T1 END MILL, SET SPINDLE TO 2250 RPM)\nM6 T1\n{_gcode.RESUME_LINE}\n"
        "M3 S2250\nG0 X60 Y0\nG0 Z20\nG1 Z5 F100\nG0 Z20\n"
        f"M5\n(TOOL CHANGE: T3 CENTRE DRILL, SET SPINDLE TO 2800 RPM)\nM6 T3\n{_gcode.RESUME_LINE}\n"
        "M3 S2800\nG0 X70 Y0\nG0 Z20\nG1 Z8 F100\nG0 Z20\n"
    )
    program = _program(tmp_path, text)
    sections = program.tool_sections()
    assert [s.name for s in sections] == ["p.nc@0", "p.nc@1", "p.nc@2"]
    # The macros move the head at each M6: a section's first move (X, Y at
    # the parked height) starts from nowhere the file knows.
    assert [len(s.moves) for s in sections] == [4, 3, 3]
    assert _gcode.check_tool_changes(program, 12.0, [1, 3]) == []
    assert _gcode.check_spindle(program, [2500, 2250, 2800]) == []
    assert [f.detail for f in _gcode.check_tool_changes(program, 12.0, [1])] == ["M6 calls [1, 3], expected [1]"]
    # An M6 with the spindle running, without its comment or before a retract.
    hot = _program(tmp_path, text.replace("G0 Z0.7874\nM5\n(TOOL CHANGE: T1 END MILL, SET SPINDLE TO 2250 RPM)\n", "", 1))
    details = " ".join(f.detail for f in _gcode.check_tool_changes(hot, 12.0, [1, 3]))
    assert "spindle on" in details and "operator comment" in details and "not retracted" in details
    # The new tool's rapid across the stock below its top.
    low = _program(tmp_path, text.replace(
        "M3 S2250\nG0 X2.3622 Y0.0000\nG0 Z0.7874", "M3 S2250\nG0 X2.0000 Y0.0000\nG0 Z0.3150\nG0 X2.3622 Y0.0000\nG0 Z0.7874"))
    assert any(f.detail.startswith("T1: G0 to X60.000") for f in _gcode.check_tool_changes(low, 12.0, [1, 3]))
    assert any("G28/G30/G53" in f.detail for f in _gcode.check_tool_changes(_program(tmp_path, text + "G53 G0 Z0\n"), 12.0, [1, 3]))


def test_a_program_that_loads_its_first_tool_does_so_before_any_move(tmp_path):
    body = "M3 S2250\nG0 X0 Y0\nG0 Z20\nG1 Z5 F100\nG0 Z20\n"
    change = f"M5\n%msg TOOL CHANGE: T1 END MILL, SET SPINDLE TO 2250 RPM\nM6 T1\n{_gcode.RESUME_LINE}\n"
    loaded = _program(tmp_path, _inches("G17 G90\nG54\n" + change + body))
    assert [s.name for s in loaded.tool_sections()] == ["p.nc@0"]
    assert _gcode.check_tool_changes(loaded, 12.0, [1], loads_first=True) == []
    # The same cut on whatever tool and length the previous file left.
    carried = _program(tmp_path, _inches("G17 G90\nG54\n" + body))
    found = _gcode.check_tool_changes(carried, 12.0, [1], loads_first=True)
    assert [f.detail for f in found] == [
        "M6 calls [], expected [1]",
        "moves or spindle words before the first M6: the program runs on the previous tool's length",
    ]
    # A move before the load.
    early = _program(tmp_path, _inches("G54\nG0 X0 Y0 Z20\n" + change + body))
    assert len(_gcode.check_tool_changes(early, 12.0, [1], loads_first=True)) == 1


_TAP_STOP = (
    "(ch-rocker-strap-tl-sub-plate-03-tap-clamp-1)\n(T6 Fisher spring tap guide)\n(Begin preamble)\nG17 G90\nG20\nG54\n"
    "M5\n%msg TOOL CHANGE: T6 Fisher spring tap guide, SPINDLE STAYS OFF. NEXT: 4-40 TAP IN CLAMP HOLE 1\n"
    f"M6 T6\n{_gcode.RESUME_LINE}\nG53 G0 Z0.0000\nG0 X1.0000 Y-1.6500\n(4-40 TAP IN CLAMP HOLE 1)\nM30\n"
)


@pytest.mark.parametrize(
    ("fault", "seeded", "detail"),
    [
        ("no retract", ("G53 G0 Z0.0000\n", ""), "first motion is not a G53 G0 Z retract"),
        ("XY before the retract", ("G53 G0 Z0.0000\nG0 X1.0000 Y-1.6500\n", "G0 X1.0000 Y-1.6500\nG53 G0 Z0.0000\n"), "first motion is not a G53"),
        ("motion before the M6", ("M5\n", "G0 X0 Y0\nM5\n"), "motion before the M6"),
        ("a part-coordinate Z", ("(4-40", "G0 Z0.2000\n(4-40"), "a Z move in part coordinates"),
        ("a feed move", ("G0 X1.0000 Y-1.6500\n", "G0 X1.0000 Y-1.6500 Z0.0400\nG1 X1.0200 Y-1.6500 Z0.0400 F4.0000\n"), "only G0 in part coordinates"),
        ("an M0 stop", ("M30\n", "M0\nM30\n"), "an M0 holds the controller"),
        ("no M30", ("M30\n", "M2\n"), "last command is not M30"),
        ("the wrong hole", ("X1.0000", "X1.0400"), "expected over"),
        ("the spindle on", ("M6 T6\n", "M6 T6\nM3 S900\n"), "the spindle stays off"),
        ("a bare M3", ("M6 T6\n", "M6 T6\nM3\n"), "M3/M4 starts the spindle"),
        ("a bare G28", ("M30\n", "G28\nM30\n"), "G28/G30 moves the guide"),
        ("the wrong tool", ("M6 T6", "M6 T5"), "M6 calls [5]"),
    ],
)
def test_a_tap_stop_file_ends_idle_over_its_hole_after_a_machine_retract(tmp_path, fault, seeded, detail):
    good = _program(tmp_path, _TAP_STOP)
    assert _gcode.check_tap_stop(good, 6, (25.4, -41.91), 0.0) == []
    assert _TAP_STOP.count(seeded[0]) == 1, fault
    bad = _program(tmp_path, _TAP_STOP.replace(seeded[0], seeded[1]))
    found = [f.detail for f in _gcode.check_tap_stop(bad, 6, (25.4, -41.91), 0.0)]
    assert any(detail in f for f in found), (fault, found)


def test_text_left_outside_a_nested_comment_is_refused(tmp_path):
    nested = _TAP_STOP.replace("(4-40 TAP IN CLAMP HOLE 1)", "(4-40 TAP IN CLAMP HOLE 1 (TOP END): JOG Z DOWN)")
    with pytest.raises(ValueError, match="text outside a comment"):
        _program(tmp_path, nested)


def test_a_tap_stop_retract_must_reach_the_machine_top(tmp_path):
    low = _program(tmp_path, _TAP_STOP.replace("G53 G0 Z0.0000", "G53 G0 Z-2.0000"))
    found = [f.detail for f in _gcode.check_tap_stop(low, 6, (25.4, -41.91), 0.0)]
    assert found == ["the G53 retract names Z-50.800, below the machine top 0.000"]


def test_probing_moves_and_their_zero_are_parsed_in_file_order(tmp_path):
    probe = (
        "G0 X0 Y0 Z20\nM5\n(TOOL CHANGE: T8 PROBE, SPINDLE OFF - PROBE IN)\nM6 T8\nG0 X-30 Y-70\nG0 Z17\nG0 X-22 Y-70\n"
        "G38.3 Z6 F150\nG38.2 X19 F150\nG38.4 X-22 F150\nG38.2 X19 F50\nG10 L20 P1 X-2.5\nG38.4 X-22 F150\nG0 Z17\n"
    )
    program = _program(tmp_path, probe)
    assert [p.code for p in program.probes] == [38.3, 38.2, 38.4, 38.2, 10.0, 38.4]
    with pytest.raises(ValueError, match="G10 L20 P1"):
        _program(tmp_path, "G10 L2 P1 X0\n")


def test_a_posted_file_that_probes_or_sets_a_work_zero_is_refused(tmp_path):
    probing = _program(tmp_path, "G20\nG0 X0 Y0 Z1\nG38.2 Z-1.0000 F2.0000\nG0 Z1\n")
    assert [(f.check, f.detail.split(":")[0]) for f in _gcode.check_no_probing(probing)] == [("probing", "line 3")]
    zeroing = _program(tmp_path, "G20\nG0 X0 Y0 Z1\nG10 L20 P1 Z0.0200\nG0 Z1\n")
    (found,) = _gcode.check_no_probing(zeroing)
    assert found.detail.startswith("line 3: G10 L20 P1")
    assert _gcode.check_no_probing(_program(tmp_path, "G20\nG0 X0 Y0 Z1\nG1 Z-0.1 F10\n")) == []


def test_spot_depth_measured_from_the_counterbore_floor_is_caught(tmp_path):
    program = _program(tmp_path, "G0 X10 Y5 Z5\nG1 Z-8.095 F100\nG0 Z5\n")
    findings = _gcode.check_holes(program, [(10.0, 5.0)], z_bottom=-3.015)
    assert [f.check for f in findings] == ["holes"]
    assert _gcode.check_holes(_program(tmp_path, "G0 X10 Y5 Z5\nG1 Z-3.015 F100\nG0 Z5\n"), [(10.0, 5.0)], -3.015) == []


def test_a_hole_with_its_own_bottom_is_held_to_it(tmp_path):
    # One spot drill, two depths: the deeper spot names its own bottom.
    text = "G0 X10 Y5 Z5\nG1 Z-0.5 F100\nG0 Z5\nG0 X0 Y0\nG1 Z-3.0 F100\nG0 Z5\n"
    assert _gcode.check_holes(_program(tmp_path, text), [(10.0, 5.0), (0.0, 0.0, -3.0)], -0.5) == []
    findings = _gcode.check_holes(_program(tmp_path, text), [(10.0, 5.0), (0.0, 0.0, -2.0)], -0.5)
    assert [f.check for f in findings] == ["holes"]


def test_a_peck_is_measured_from_the_deepest_point_drilled_not_its_reentry(tmp_path):
    # From the floor at Z-2: two 4 mm pecks, each re-entering .5 above the last.
    pecks = "G0 X10 Y5 Z5\nG0 Z-1.5\nG1 Z-6 F40\nG0 Z5\nG0 Z-5.5\nG1 Z{} F{}\nG0 Z5\n"
    assert _gcode.check_pecks(_program(tmp_path, pecks.format(-10, 40)), -2.0, 4.0, 40.0) == []
    too_deep = _gcode.check_pecks(_program(tmp_path, pecks.format(-10.5, 40)), -2.0, 4.0, 40.0)
    assert ["4.500 in one peck" in f.detail for f in too_deep] == [True]
    too_fast = _gcode.check_pecks(_program(tmp_path, pecks.format(-10, 60)), -2.0, 4.0, 40.0)
    assert ["F60.00 over" in f.detail for f in too_fast] == [True]
    assert [f.check for f in _gcode.check_pecks(_program(tmp_path, "G0 X10 Y5 Z5\n"), -2.0, 4.0, 40.0)] == ["pecks"]


def test_a_peck_split_at_its_start_feed_is_one_peck(tmp_path):
    # From the floor at Z-2: the first 1 mm at F20, then on at F40, no
    # retract between: one peck, held to the peck and to the start feed.
    text = "G0 X10 Y5 Z5\nG0 Z-1.5\nG1 Z-3 F{}\nG1 Z{} F40\nG0 Z5\n"
    assert _gcode.check_pecks(_program(tmp_path, text.format(20, -6)), -2.0, 4.0, 40.0, (1.0, 20.0)) == []
    too_deep = _gcode.check_pecks(_program(tmp_path, text.format(20, -7)), -2.0, 4.0, 40.0, (1.0, 20.0))
    assert ["5.000 in one peck" in f.detail for f in too_deep] == [True]
    fast_start = _gcode.check_pecks(_program(tmp_path, text.format(40, -6)), -2.0, 4.0, 40.0, (1.0, 20.0))
    assert ["over the start feed" in f.detail for f in fast_start] == [True]
    # The full feed starting short of the start depth cuts inside the band.
    short = "G0 X10 Y5 Z5\nG0 Z-1.5\nG1 Z-2.5 F20\nG1 Z-6 F40\nG0 Z5\n"
    assert ["over the start feed" in f.detail for f in _gcode.check_pecks(_program(tmp_path, short), -2.0, 4.0, 40.0, (1.0, 20.0))] == [True]


def test_rapid_below_the_stock_top_is_caught_but_peck_reentry_is_not(tmp_path):
    entering = _program(tmp_path, "G0 X10 Y5 Z5\nG0 Z-0.5\nG1 Z-4 F100\nG0 Z5\n")
    assert [f.check for f in _gcode.check_rapids_clear(entering, 0.0, [(10.0, 5.0)])] == ["rapid"]
    pecking = _program(tmp_path, "G0 X10 Y5 Z5\nG1 Z-4 F100\nG0 Z5\nG0 Z-3.9\nG1 Z-8 F100\nG0 Z5\n")
    assert _gcode.check_rapids_clear(pecking, 0.0, [(10.0, 5.0)]) == []


def test_a_hole_with_its_own_stock_top_holds_rapids_above_it(tmp_path):
    # A spot on a boss 2 mm over the section's lower top: the R plane over the
    # boss passes, a rapid into the boss is caught, a hole on the low top
    # may still rapid to just above it.
    over = _program(tmp_path, "G0 X10 Y5 Z5\nG0 Z3\nG1 Z1.5 F100\nG0 Z5\nG0 X40\nG0 Z1\nG1 Z-0.5 F100\nG0 Z5\n")
    assert _gcode.check_rapids_clear(over, 0.0, [(10.0, 5.0, 2.0), (40.0, 5.0, 0.0)]) == []
    into = _program(tmp_path, "G0 X10 Y5 Z5\nG0 Z1.8\nG1 Z1.5 F100\nG0 Z5\n")
    assert [f.check for f in _gcode.check_rapids_clear(into, 0.0, [(10.0, 5.0, 2.0)])] == ["rapid"]


def test_slot_cut_from_the_outside_is_caught(tmp_path):
    # Cutter-centre X 9.003 to 35.165 and counter-clockwise: the outside contour.
    program = _program(tmp_path, "G0 X9.003 Y-50 Z5\nG1 Z-12.446 F100\nG3 X35.165 Y-50 I13.081 J0\nG0 Z5\n")
    window = ((0.0, 45.0), (-60.0, -40.0))
    findings = _gcode.check_bounds(program, window, (21.703, 22.465), (-50.0, -50.0), -12.446, "G2")
    assert {f.check for f in findings} == {"bounds"}
    assert len(findings) == 2


def test_side_step_over_the_plan_limit_is_caught(tmp_path):
    program = _program(tmp_path, "G0 X0 Y-12.7 Z5\nG1 Z-14 F100\nG1 X400\nG1 Y-6.35\nG1 X0\nG0 Z5\n")
    kwargs = {"axis": "Y", "raw": -12.7, "span": 200.0, "below_z": 0.0}
    findings = _gcode.check_side_passes(program, final=-6.35, max_step=2.0, direction=-1.0, **kwargs)
    assert any("removes" in f.detail for f in findings)


def test_finish_pass_heavier_than_the_finish_step_is_caught(tmp_path):
    # Roughing steps within 2.032, but the last pass takes 0.5 where 0.254 is planned.
    program = _program(tmp_path, (
        "G0 X0 Y-12.7 Z5\nG1 Z-14 F100\nG1 X400\nG0 Z5\nG0 X0 Y-6.85\nG1 Z-14\nG1 X400\nG0 Z5\n"
        "G0 X0 Y-6.35\nG1 Z-14\nG1 X400\nG0 Z5\n"
    ))
    kwargs = {"axis": "Y", "raw": -12.7, "span": 200.0, "below_z": 0.0, "max_step": 6.0, "direction": 1.0}
    assert _gcode.check_side_passes(program, final=-6.35, **kwargs) == []
    findings = _gcode.check_side_passes(program, final=-6.35, finish=0.254, **kwargs)
    assert [f.detail for f in findings] == ["Y -6.350 removes 0.500 > 0.254"]


def test_a_step_of_exactly_the_limit_passes_once_both_ends_round_to_the_inch_grid(tmp_path):
    # True stations 0.0214 and 3.0214 mm, a 3.000 step, post as Y0.0008 and
    # Y0.1190 (0.02032 and 3.02260 mm): within the two roundings' 0.00254.
    program = _program(tmp_path, (
        "G20\nG0 X0 Y0.0008 Z0.2\nG1 Z-0.5 F10\nG1 X15\nG0 Z0.2\nG0 X0 Y0.1190\nG1 Z-0.5\nG1 X15\nG0 Z0.2\n"
    ))
    kwargs = {"axis": "Y", "raw": 0.0214, "span": 200.0, "below_z": 0.0, "max_step": 3.0, "direction": 1.0}
    assert _gcode.check_side_passes(program, final=3.0214, **kwargs) == []


def test_a_climb_roughing_pass_is_caught(tmp_path):
    # The edge settings were measured conventional: a roughing pass cut the
    # other way (a zigzag edge) fails even when the final pass is right.
    program = _program(tmp_path, "G0 X0 Y-8 Z5\nG1 Z-7 F100\nG1 X400\nG1 Y-6.35\nG1 X0\nG0 Z5\nG0 X0\nG1 Z-7\nG1 X400\nG0 Z5\n")
    kwargs = {"axis": "Y", "final": -6.35, "raw": -9.0, "max_step": 2.0, "direction": 1.0, "span": 200.0, "below_z": 0.0}
    assert [f.detail for f in _gcode.check_side_passes(program, **kwargs)] == ["Y -6.350 Z -7.000: pass does not run +X"]


# A left end milled with the cutter's side (pd-platen-guide-05-ends-drill, #3669): the
# passes step from raw X-7.62 toward final X-6.35, so the rail lies +X of them.
_END_KWARGS = {"axis": "X", "final": -6.35, "raw": -7.62, "max_step": 1.27, "span": 20.0, "below_z": 10.0}
_END_DOWN = "G0 X-6.35 Y8.89 Z15\nG1 Z-0.5 F500\nG1 Y-17.65\nG0 Z15\n"
_END_UP = "G0 X-6.35 Y-17.65 Z15\nG1 Z-0.5 F500\nG1 Y8.89\nG0 Z15\n"


def test_a_declared_conventional_side_pass_is_judged_from_its_path_stock_side_and_spindle(tmp_path):
    # Under M3 (clockwise seen from above) a -Y pass has the rail on the
    # cutter's left: conventional. The same pass reversed has it on the right:
    # climb, which the posted pd-platen-guide-05-ends-drill and pd-platen-bottom-guide-05-ends-drill cut while their recipes said
    # conventional (#3669).
    down = _program(tmp_path, "M3 S2650\n" + _END_DOWN)
    assert _gcode.check_side_passes(down, direction=-1.0, cut="conventional", **_END_KWARGS) == []
    up = _program(tmp_path, "M3 S2650\n" + _END_UP)
    assert [f.detail for f in _gcode.check_side_passes(up, direction=1.0, cut="conventional", **_END_KWARGS)] == [
        "X -6.350 Z -0.500: pass runs +Y with the stock on the cutter's right under M3: climb, declared conventional"
    ]
    assert _gcode.check_side_passes(up, direction=1.0, cut="climb", **_END_KWARGS) == []


def test_the_counter_clockwise_spindle_reverses_the_cut_direction(tmp_path):
    down = _program(tmp_path, "M4 S2650\n" + _END_DOWN)
    assert [f.detail for f in _gcode.check_side_passes(down, direction=-1.0, cut="conventional", **_END_KWARGS)] == [
        "X -6.350 Z -0.500: pass runs -Y with the stock on the cutter's left under M4: climb, declared conventional"
    ]
    up = _program(tmp_path, "M4 S2650\n" + _END_UP)
    assert _gcode.check_side_passes(up, direction=1.0, cut="conventional", **_END_KWARGS) == []
    # The turn in force at each pass counts: M5 then M3 before the pass is M3.
    restarted = _program(tmp_path, "M4 S2650\nM5\nM3 S2650\n" + _END_DOWN)
    assert _gcode.check_side_passes(restarted, direction=-1.0, cut="conventional", **_END_KWARGS) == []


def test_an_edge_pass_along_x_is_judged_the_same_way(tmp_path):
    # The stock +Y of passes stepping from Y-9 to Y-6.35: a +X pass has it on
    # the cutter's left (conventional under M3), a -X pass on its right.
    kwargs = {"axis": "Y", "final": -6.35, "raw": -9.0, "max_step": 3.0, "span": 200.0, "below_z": 0.0}
    plus = _program(tmp_path, "M3 S2000\nG0 X0 Y-6.35 Z5\nG1 Z-7 F100\nG1 X400\nG0 Z5\n")
    assert _gcode.check_side_passes(plus, direction=1.0, cut="conventional", **kwargs) == []
    minus = _program(tmp_path, "M3 S2000\nG0 X400 Y-6.35 Z5\nG1 Z-7 F100\nG1 X0\nG0 Z5\n")
    assert [f.check for f in _gcode.check_side_passes(minus, direction=-1.0, cut="conventional", **kwargs)] == ["cut"]


def test_an_undeclared_side_cut_is_not_judged_and_a_stopped_spindle_fails_a_declared_one(tmp_path):
    up = _program(tmp_path, "M3 S2650\n" + _END_UP)
    assert _gcode.check_side_passes(up, direction=1.0, **_END_KWARGS) == []
    stopped = _program(tmp_path, _END_DOWN)
    assert [f.detail for f in _gcode.check_side_passes(stopped, direction=-1.0, cut="conventional", **_END_KWARGS)] == [
        "X -6.350 Z -0.500: spindle stopped (no M3/M4 in force), declared conventional"
    ]
    with pytest.raises(ValueError, match="cut 'up'"):
        _gcode.check_side_passes(up, direction=1.0, cut="up", **_END_KWARGS)


def test_side_pass_deeper_than_the_measured_stepdown_is_caught(tmp_path):
    # The edge settings hold only within 7.62 mm deep (dechatter v11): one
    # 14.732 mm level fails, two even 7.366 mm levels pass, and each station is
    # judged alone, so a roughing station's two levels cannot cover a finish
    # pass cut at full depth (Codjiflo on #2846).
    kwargs = {"axis": "Y", "final": -6.35, "raw": -10.0, "max_step": 4.1, "direction": 1.0,
              "span": 200.0, "below_z": 0.0, "max_stepdown": 7.62}
    one = _program(tmp_path, "G0 X0 Y-6.35 Z5\nG1 Z-14.732 F100\nG1 X400\nG0 Z5\n")
    assert [f.detail for f in _gcode.check_side_passes(one, **kwargs)] == ["Y -6.350: Z -14.732 steps down 14.732 > 7.620"]
    two = _program(tmp_path, "G0 X0 Y-6.35 Z5\nG1 Z-7.366 F100\nG1 X400\nG0 Z5\nG0 X0\nG1 Z-14.732\nG1 X400\nG0 Z5\n")
    assert _gcode.check_side_passes(two, **kwargs) == []
    rough_levels_finish_full = _program(tmp_path, (
        "G0 X0 Y-8 Z5\nG1 Z-7.366 F100\nG1 X400\nG0 Z5\nG0 X0\nG1 Z-14.732\nG1 X400\nG0 Z5\n"
        "G0 X0 Y-6.35\nG1 Z-14.732\nG1 X400\nG0 Z5\n"
    ))
    findings = _gcode.check_side_passes(rough_levels_finish_full, **kwargs)
    assert [f.detail for f in findings] == ["Y -6.350: Z -14.732 steps down 14.732 > 7.620"]


def test_rapid_after_a_machine_retract_keeps_its_motion(tmp_path):
    # A G0 set on a machine-coordinate retract (G53) stays modal after a G1 cut,
    # and a G28 G91 Z0 / G90 pair leaves absolute mode. A rapid straight into
    # the stock from that unknown start, in one block or split over several,
    # is still caught.
    for descent in ("X30 Y5 Z-2", "X30 Y5\nZ5\nZ-2"):
        text = f"G0 X10 Y5 Z5\nG1 Z-1 F100\nG90 G53 G0 Z0\nG28 G91 Z0\nG90\n{descent}\n"
        findings = _gcode.check_rapids_clear(_program(tmp_path, text), 0.0)
        assert [f.check for f in findings] == ["rapid"], descent


def test_bare_home_forgets_every_axis(tmp_path):
    # A bare G28 homes every axis, so the G0 X/Y move after it is not a rapid at
    # the pre-home depth Z-3 (which the stale position would report).
    program = _program(tmp_path, "G0 X10 Y5 Z5\nG1 Z-3 F100\nG28\nG0 X40 Y5\n")
    assert _gcode.check_rapids_clear(program, 0.0, [(10.0, 5.0)]) == []


def test_incremental_moves_and_radius_arcs_are_refused(tmp_path):
    with pytest.raises(ValueError, match="G91"):
        _program(tmp_path, "G0 X0 Y0 Z5\nG91\nG1 X10 F100\n")
    with pytest.raises(ValueError, match="R-form"):
        _program(tmp_path, "G0 X0 Y0 Z5\nG1 Z-1 F100\nG2 X10 Y0 R5\n")


def test_lateral_feed_below_the_stock_top_is_caught(tmp_path):
    # A G1 link between two holes at Z-1 drags the drill through the part; a G0
    # check alone passes it (Codjiflo round 3 on #2832).
    text = "G0 X10 Y5 Z5\nG1 Z-3 F100\nG1 Z-1\nG1 X40\nG1 Z-3\nG0 Z5\n"
    program = _program(tmp_path, text)
    assert _gcode.check_rapids_clear(program, 0.0, [(10.0, 5.0), (40.0, 5.0)]) == []
    assert [f.check for f in _gcode.check_vertical_below_top(program, 0.0)] == ["lateral"]


def test_arcs_measure_their_true_length_in_every_plane(tmp_path):
    # A clockwise quarter in XY, Fusion's G18 ramp-in quarter (from the base-bar
    # face program), a full circle and a helix.
    program = _program(tmp_path, (
        "G0 X0 Y10 Z5\nG1 Z0 F100\nG2 X10 Y0 I0 J-10\n"
        "G0 X-13.875 Z14.224\nG18 G2 X-11.97 Z12.319 I1.905 K0\n"
        "G17 G0 X10 Y0 Z0\nG3 X10 Y0 I-10 J0\n"
        "G2 X10 Y0 Z-3 I-10 J0\n"
    ))
    arcs = [m.length for m in program.cutting if m.centre is not None]
    assert arcs == pytest.approx([5 * math.pi, 1.905 * math.pi / 2, 20 * math.pi, math.hypot(20 * math.pi, 3)])


def test_cycle_time_splits_cutting_air_and_rapid(tmp_path):
    # 10 mm rapid; a 10 mm plunge from Z5 to Z-5 at 100 mm/min, half above the
    # top; a 100 mm cut at 200; a 50 mm feed move at Z5 (air) at 200.
    program = _program(tmp_path, "G0 X0 Y0 Z5\nG0 X10\nG1 Z-5 F100\nG1 X110 F200\nG1 Z5\nG1 X60\n")
    t = _gcode.cycle_time(program, rapid_mm_min=1000.0, z_top=0.0)
    assert t.rapid == pytest.approx(10 / 1000)
    assert t.cutting == pytest.approx(5 / 100 + 100 / 200 + 5 / 200)
    assert t.air == pytest.approx(5 / 100 + 5 / 200 + 50 / 200)
    assert t.total == pytest.approx(t.cutting + t.air + t.rapid)


def test_feed_through_the_air_above_the_stock_is_caught(tmp_path):
    # Fusion Personal's S2 links: a 444 mm G1 return at Z5 above the blank.
    program = _program(tmp_path, "G0 X0 Y0 Z5\nG1 Z-7 F400\nG1 X444\nG1 Z5\nG1 X0\nG1 Z-7\n")
    findings = _gcode.check_air_feed(program, 0.0)
    assert [f.check for f in findings] == ["air_feed"]
    assert "444.000 mm" in findings[0].detail
    # A plunge that crosses the top is never wholly above it.
    assert _gcode.check_air_feed(_program(tmp_path, "G0 X0 Y0 Z3\nG1 Z-7 F60\nG1 X444 F400\nG0 Z60\n"), 0.0) == []


def test_the_table_reaching_the_column_is_caught_even_by_an_arc(tmp_path):
    """The table's back edge 140 behind program Y0, the column 190.5 behind
    the spindle: at Y-40 it stays 10.5 short of it; an arc whose ends stay at
    Y-40 but whose bottom dips to Y-50 brings it within .5."""
    table = [{"name": "the table", "y": (-70.0, 140.0)}]
    straight = _program(tmp_path, "G0 X0 Y-40 Z5\nG1 Z-1 F100\nG1 X20\nG0 Z5\n")
    assert _gcode.check_column(straight, table, 190.5, 10.0) == []
    arc = _program(tmp_path, "G0 X0 Y-40 Z5\nG1 Z-1 F100\nG3 X20 Y-40 I10 J0\nG0 Z5\n")
    findings = _gcode.check_column(arc, table, 190.5, 10.0)
    assert [f.check for f in findings] == ["column"]
    assert "Y-50.000" in findings[0].detail


def test_only_what_an_overhang_puts_behind_the_spindle_reaches_the_column(tmp_path):
    """A bar overhanging the table's back edge by 5 is judged at its own end:
    a program reaching Y-40 keeps the 140 table edge clear but brings the
    bar's 145 end within 5.5; a nut circle counts to its far side."""
    program = _program(tmp_path, "G0 X0 Y-40 Z5\nG1 Z-1 F100\nG1 X20\nG0 Z5\n")
    table = {"name": "the table", "y": (-70.0, 140.0)}
    bar = {"name": "an outrigger bar", "y": (-100.0, 145.0)}
    nut = {"name": "a stud and nut", "centre": [0.0, 134.0], "radius": 11.0}
    assert _gcode.check_column(program, [table], 190.5, 10.0) == []
    for solid in (bar, nut):
        (finding,) = _gcode.check_column(program, [table, solid], 190.5, 10.0)
        assert solid["name"] in finding.detail and "Y145.000" in finding.detail


def test_full_length_return_is_caught(tmp_path):
    one_way = _program(tmp_path, "G0 X0 Y-8 Z5\nG1 Z-7 F400\nG1 X444\nG0 Z60\nG0 X0\nG0 Z5\nG1 Z-7\nG1 X444\nG0 Z60\n")
    assert [f.check for f in _gcode.check_no_return(one_way, "X", 220.0)] == ["return"]
    alternating = _program(tmp_path, "G0 X0 Y-8 Z5\nG1 Z-7 F400\nG1 X444\nG0 Z60\nG0 Y148\nG0 Z5\nG1 Z-7\nG1 X0\nG0 Z60\n")
    assert _gcode.check_no_return(alternating, "X", 220.0) == []


def _face(rows: list[float]) -> str:
    """Zigzag passes along X at ``rows`` (cutter-centre Y), in that order."""
    text = f"G0 X-30 Y{rows[0]} Z20\nG1 Z12 F100\n"
    for i, row in enumerate(rows):
        text += f"G1 Y{row}\nG1 X{470 if i % 2 == 0 else -30}\n"
    return text + "G0 Z20\n"


def test_face_passes_must_zigzag_within_the_engagement_and_cover_the_face(tmp_path):
    # Each pass may take at most the plan's radial width of uncut stock, the
    # first pass included: FreeCAD's MillFace cut its edge line first, nearly
    # full width, while its centres sat within the stepover.
    kwargs = {"z": 12.0, "y": (-140.0, 0.0), "max_engagement": 15.24, "radius": 9.525, "corner": 0.0, "span": 200.0, "overhang": 0.5}
    # Ten 14 mm bites from Y0 down, the first cutter 4.475 below Y0, the last
    # reaching 0.5 past -140.
    rows = [9.525 - 14.0 * (k + 1) for k in range(9)] + [-131.025]
    assert _gcode.check_face_passes(_program(tmp_path, _face(rows)), **kwargs) == []
    edge_first = [-9.0] + [9.525 - 14.0 * (k + 1) for k in range(1, 9)] + [-131.025]
    details = [f.detail for f in _gcode.check_face_passes(_program(tmp_path, _face(edge_first)), **kwargs)]
    assert details == ["pass at Y -9.000 engages 18.525 > 15.240"]
    one_way = "G0 X-30 Y-130.5 Z20\nG1 Z12 F100\nG1 X470\nG0 Z20\nG0 X-30 Y-115.5\nG1 Z12\nG1 X470\nG0 Z20\n"
    details = [f.detail for f in _gcode.check_face_passes(_program(tmp_path, one_way), **kwargs)]
    assert details[0] == "passes at Y -130.500 and Y -115.500 run the same way"
    assert details[-1].startswith("flat end covers")
    # Bites within the engagement but a strip left uncut between two passes.
    gappy = rows[:4] + [rows[4] - 20.0] + [r - 20.0 for r in rows[5:]]
    assert any("clearing" in f.detail for f in _gcode.check_face_passes(_program(tmp_path, _face(gappy)), **kwargs))
    # The same passes with a .020 x 45 deg corner chamfer: the last pass's
    # flat end reaches only 0.042 past -140, the chamfer's ramp over the edge.
    chamfered = {**kwargs, "corner": 0.508}
    details = [f.detail for f in _gcode.check_face_passes(_program(tmp_path, _face(rows)), **chamfered)]
    assert details == ["flat end covers Y[-140.042,4.542] clearing 140.000 of face Y[-140.000,0.000] ±0.500"]


def test_face_stations_reach_past_both_edges_with_the_flat_end(tmp_path):
    """The column clamp's 3/4 in blank under the chamfered 1/2 in end mill:
    three passes (the old layout took four), the flat end 5.842 past the
    first pass's edge and 4.326 past the last's (the old layout left 7.3 and
    -0.008), and the passes pass the check that the old layout fails."""
    import _cam_face

    y, radius, corner = (-19.05, 0.0), 6.35, 0.508
    rows = _cam_face.stations(y, radius, corner, 6.35, 0.5)
    assert rows == [0.0, -6.35, -17.534]
    kwargs = {"z": 12.0, "y": y, "max_engagement": 6.35, "radius": radius, "corner": corner, "span": 200.0, "overhang": 0.5}
    assert _gcode.check_face_passes(_program(tmp_path, _face(rows)), **kwargs) == []
    old = [round(-4.8875 * k + 6.35 - 4.8875, 3) for k in range(4)]
    assert [f.detail[:15] for f in _gcode.check_face_passes(_program(tmp_path, _face(old)), **kwargs)] == ["flat end covers"]
    # Where the pass count allows, the last pass reaches as far as the first.
    assert _cam_face.stations((-12.827, 0.0), radius, corner, 6.35, 0.5) == [0.0, -6.35, -12.827]
    # A face narrower than a bite takes one centred pass.
    assert _cam_face.stations((-5.0, 0.0), radius, corner, 6.35, 0.5) == [-2.5]
    # Stock past the low edge (a fence top faced above its plate): the last
    # pass reaches only the overhang past it, every bite there counted.
    assert _cam_face.stations((0.0, 12.7), 6.35, 0.0, 4.5667, 0.5) == [14.483, 9.917, -1.783]
    assert _cam_face.stations((0.0, 12.7), 6.35, 0.0, 4.5667, 0.5, _cam_face.Beyond.STOCK) == [14.483, 10.167, 5.85]
    assert _cam_face.corner_mm("endmill-ferrous-1-2-var-4fl") == pytest.approx(0.508)
    assert _cam_face.corner_mm("endmill-ferrous-3-8-var-r015") == pytest.approx(0.381)
    assert _cam_face.corner_mm("endmill-carbide-3fl-1-2") == 0.0


# A 10 x 10 outline whose top edge is a minor arc about (5, -20), anticlockwise
# (conventional outside with a clockwise spindle), each element held to 0.05.
_OUTLINE = [
    {"name": "bottom", "start": (0.0, 0.0), "end": (10.0, 0.0), "tol": 0.05},
    {"name": "right", "start": (10.0, 0.0), "end": (10.0, 10.0), "tol": 0.05},
    {
        "name": "top",
        "start": (10.0, 10.0),
        "end": (0.0, 10.0),
        "centre": (5.0, -20.0),
        "tol": 0.05,
    },
    {"name": "left", "start": (0.0, 10.0), "end": (0.0, 0.0), "tol": 0.05},
]
# The top arc's outward normal at (10, 10).
_N = (5.0 / math.hypot(5.0, 30.0), 30.0 / math.hypot(5.0, 30.0))
_ONE_PASS = {
    "elements": _OUTLINE,
    "passes": [{"offset": 1.0, "levels": [-1.0, -2.0]}],
    "z_top": 0.0,
}


def _loop(z: float, r: float = 1.0) -> str:
    """One anticlockwise lap at cutter-centre offset ``r`` round ``_OUTLINE``,
    from and back to (5, -r), at depth ``z``; its corners are radius-r arcs."""
    nx, ny = _N
    return (
        f"G1 X5 Y{-r:g} Z{z} F100\nG1 X10 Y{-r:g}\nG3 X{10 + r:g} Y0 I0 J{r:g}\n"
        f"G1 X{10 + r:g} Y10\nG3 X{10 + r * nx:.4f} Y{10 + r * ny:.4f} I{-r:g} J0\n"
        f"G3 X{-r * nx:.4f} Y{10 + r * ny:.4f} I{-5 - r * nx:.4f} J{-30 - r * ny:.4f}\n"
        f"G3 X{-r:g} Y10 I{r * nx:.4f} J{-r * ny:.4f}\nG1 X{-r:g} Y0\n"
        f"G3 X0 Y{-r:g} I{r:g} J0\nG1 X5 Y{-r:g}\n"
    )


def _outline(tmp_path: Path, text: str, **kwargs) -> list[str]:
    return [
        f.detail
        for f in _gcode.check_outline(_program(tmp_path, text), **_ONE_PASS, **kwargs)
    ]


def test_outline_passes_hold_their_offset_direction_levels_and_coverage(tmp_path):
    good = "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _loop(-2.0) + "G0 Z5\n"
    assert _outline(tmp_path, good) == []
    # The bottom run 0.2 mm into the part: a gouge, and that side left uncut.
    first = "G1 X5 Y-1 Z-2.0 F100\nG1 X10 Y-1\nG3 X11 Y0 I0 J1"
    gouge = good.replace(
        first, "G1 X5 Y-0.8 Z-2.0 F100\nG1 X10 Y-0.8\nG3 X11 Y0.2 I0 J1"
    )
    assert any(
        "off every pass offset" in d and "0.800 from bottom" in d
        for d in _outline(tmp_path, gouge)
    )
    # The second lap clockwise round the part (climb), on the same offset path.
    nx, ny = _N
    clockwise = (
        "G1 X5 Y-1 Z-2.0 F100\nG1 X0 Y-1\nG2 X-1 Y0 I0 J1\nG1 X-1 Y10\n"
        f"G2 X{-nx:.4f} Y{10 + ny:.4f} I1 J0\n"
        f"G2 X{10 + nx:.4f} Y{10 + ny:.4f} I{5 + nx:.4f} J{-30 - ny:.4f}\n"
        f"G2 X11 Y10 I{-nx:.4f} J{-ny:.4f}\nG1 X11 Y0\nG2 X10 Y-1 I-1 J0\nG1 X5 Y-1\n"
    )
    climb = _outline(tmp_path, "G0 X5 Y-1 Z5\n" + _loop(-1.0) + clockwise + "G0 Z5\n")
    assert len(climb) == 1 and "against the outline's way" in climb[0]
    # A level the plan does not list, and a listed level never cut.
    stray = _outline(tmp_path, "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _loop(-1.5) + "G0 Z5\n")
    assert any("off the levels" in d for d in stray)
    assert any("uncut at Z-2.000" in d for d in stray)


def test_a_pass_with_an_x_range_runs_round_that_end_only_and_before_its_lap(tmp_path):
    nx, ny = _N
    end_y = -20 + math.sqrt((math.hypot(5.0, 30.0) + 1) ** 2 - 9)
    end = (
        "G0 X8 Y-1\nG1 Z-0.5 F100\nG1 X10 Y-1\nG3 X11 Y0 I0 J1\nG1 X11 Y10\n"
        f"G3 X{10 + nx:.4f} Y{10 + ny:.4f} I-1 J0\n"
        f"G3 X8 Y{end_y:.4f} I{-5 - nx:.4f} J{-30 - ny:.4f}\nG0 Z5\n"
    )
    lap = "G0 X5 Y-1\n" + _loop(-1.0) + "G0 Z5\n"
    passes = [
        {"offset": 1.0, "levels": [-0.5], "x": [(8.0, math.inf)]},
        {"offset": 1.0, "levels": [-1.0]},
    ]

    def found(text: str, tol: float | None = None) -> list[str]:
        program = _program(tmp_path, "G0 X5 Y-1 Z5\n" + text)
        outline = [e | {"tol": tol or e["tol"]} for e in _OUTLINE]
        return [f.detail for f in _gcode.check_outline(program, outline, passes, 0.0)]

    assert found(end + lap) == []
    # A tight band: the entry point itself is cut, and the arc's part under
    # the last cutter centre is the pass's end; a late entry leaves a patch.
    assert found(end + lap, 0.02) == []
    assert any(
        "bottom at X" in d
        for d in found(end.replace("G0 X8 Y-1", "G0 X9.5 Y-1") + lap, 0.02)
    )
    # An entry before the range starts, by less than a sampling step.
    assert any(
        "off every pass offset" in d
        for d in found(end.replace("G0 X8 Y-1", "G0 X7.9 Y-1") + lap)
    )
    # The end wall, the cutter's centre within the range beside it, left out.
    skip = end.replace("G1 X11 Y10\n", "G0 Z5\nG0 X11 Y10\nG1 Z-0.5\n")
    assert skip != end
    assert any("right at X10.000" in d for d in found(skip + lap))
    # The end pass left out, cut after its lap, or run round the whole part.
    assert any("uncut at Z-0.500" in d for d in found(lap))
    assert any("after a later pass" in d for d in found(lap + end))
    assert any(
        "off every pass offset" in d
        for d in found("G0 X5 Y-1\n" + _loop(-0.5) + "G0 Z5\n" + lap)
    )


def test_an_outline_within_circles_skips_other_work_in_its_tool_section(tmp_path):
    good = "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _loop(-2.0) + "G0 Z5\n"
    # A face pass along -X at a level of its own, 30 mm off, before the
    # outline in the same section.
    face = "G0 X60 Y40 Z5\nG1 Z-0.5 F100\nG1 X30\nG0 Z5\n"
    region = [{"centre": (5.0, 5.0), "radius": 12.0}]
    assert _outline(tmp_path, face + good) != []
    assert _outline(tmp_path, face + good, within=region) == []
    # Inside the circles the outline is still judged: a gouge is caught.
    gouge = good.replace(
        "G1 X5 Y-1 Z-2.0 F100\nG1 X10 Y-1\nG3 X11 Y0 I0 J1",
        "G1 X5 Y-0.8 Z-2.0 F100\nG1 X10 Y-0.8\nG3 X11 Y0.2 I0 J1",
    )
    assert any(
        "off every pass offset" in d for d in _outline(tmp_path, face + gouge, within=region)
    )
    # A move from outside the circles into them is the outline's to judge:
    # it reaches in at a pass level, off every offset.
    straddle = "G0 X30 Y5 Z5\nG1 Z-1.0 F100\nG1 X14\nG0 Z5\n"
    assert any(
        "off every pass offset" in d
        for d in _outline(tmp_path, straddle + good, within=region)
    )


def test_a_step_back_along_an_outline_counts_past_a_posted_rounding_whatever_the_elements_length(tmp_path):
    # The bottom run's tangent spans its 10 mm edge: a step back 0.002 mm, under
    # two inch roundings, is no backward cut; 0.010 is.
    first = "G1 X5 Y-1 Z-1.0 F100\nG1 X10 Y-1"
    good = "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _loop(-2.0) + "G0 Z5\n"
    assert _outline(tmp_path, good.replace(first, "G1 X5 Y-1 Z-1.0 F100\nG1 X4.998 Y-1\nG1 X10 Y-1")) == []
    back = _outline(tmp_path, good.replace(first, "G1 X5 Y-1 Z-1.0 F100\nG1 X4.99 Y-1\nG1 X10 Y-1"))
    assert len(back) == 1 and "against the outline's way" in back[0]


def test_a_declared_outline_cut_is_judged_from_the_path_and_the_part_side(tmp_path):
    good = "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _loop(-2.0) + "G0 Z5\n"
    # Anticlockwise round the part (on the elements' left) under M3: conventional
    # at every point, the G3 corner arcs included.
    assert _outline(tmp_path, "M3 S2800\n" + good, cut="conventional", part="left") == []
    climb = _outline(tmp_path, "M3 S2800\n" + good, cut="climb", part="left")
    assert len(climb) == 1 and "cutting conventional (the part on the cutter's left under M3), declared climb" in climb[0]
    # M4 turns the same path into climb.
    assert _outline(tmp_path, "M4 S2800\n" + good, cut="climb", part="left") == []
    # The part declared on the side the cutter runs: every centre is in it.
    inside = _outline(tmp_path, "M3 S2800\n" + good, cut="conventional", part="right")
    assert any("cutter centres on the part's side (right)" in d for d in inside)
    stopped = _outline(tmp_path, good, cut="conventional", part="left")
    assert len(stopped) == 1 and "spindle stopped" in stopped[0]
    for kwargs in ({"cut": "conventional"}, {"part": "left"}, {"cut": "conventional", "part": "up"}):
        with pytest.raises(ValueError, match="cut and part go together"):
            _outline(tmp_path, good, **kwargs)


# An L-shaped part, anticlockwise, its inside corner a concave R2 fillet about
# (6, 6) running clockwise (the path turns right there).
_L_OUTLINE = [
    {"name": "bottom", "start": (0.0, 0.0), "end": (10.0, 0.0), "tol": 0.05},
    {"name": "right", "start": (10.0, 0.0), "end": (10.0, 4.0), "tol": 0.05},
    {"name": "step", "start": (10.0, 4.0), "end": (6.0, 4.0), "tol": 0.05},
    {"name": "fillet", "start": (6.0, 4.0), "end": (4.0, 6.0), "centre": (6.0, 6.0), "tol": 0.05},
    {"name": "riser", "start": (4.0, 6.0), "end": (4.0, 10.0), "tol": 0.05},
    {"name": "top", "start": (4.0, 10.0), "end": (0.0, 10.0), "tol": 0.05},
    {"name": "left", "start": (0.0, 10.0), "end": (0.0, 0.0), "tol": 0.05},
]
# Offset 1 outside: G3 round the convex corners, G2 round the concave fillet.
_L_LAP = (
    "G1 X5 Y-1 Z-1 F100\nG1 X10 Y-1\nG3 X11 Y0 I0 J1\nG1 X11 Y4\nG3 X10 Y5 I-1 J0\n"
    "G1 X6 Y5\nG2 X5 Y6 I0 J1\nG1 X5 Y10\nG3 X4 Y11 I-1 J0\nG1 X0 Y11\nG3 X-1 Y10 I0 J-1\n"
    "G1 X-1 Y0\nG3 X0 Y-1 I1 J0\nG1 X5 Y-1\n"
)


def test_a_concave_corner_arc_of_an_anticlockwise_outline_is_still_conventional(tmp_path):
    # G2 or G3 alone cannot tell climb from conventional: the fillet's G2 keeps
    # the part on the cutter's left like the G3 corners (#3690, dt-cone-swing-platform-08-outline's 20 G2).
    passes = [{"offset": 1.0, "levels": [-1.0]}]
    program = _program(tmp_path, "M3 S2800\nG0 X5 Y-1 Z5\n" + _L_LAP + "G0 Z5\n")
    assert [m.motion for m in program.cutting].count(_gcode.Motion.ARC_CW) == 1
    found = _gcode.check_outline(program, _L_OUTLINE, passes, 0.0, cut="conventional", part="left")
    assert found == []
    found = _gcode.check_outline(program, _L_OUTLINE, passes, 0.0, cut="climb", part="left")
    assert [f.check for f in found] == ["cut"]


# A bore's finish circle and a boss's round about the same axis (5, 5).
_BORE_G2 = "G0 X7 Y5 Z5\nG1 Z-1 F100\nG2 X7 Y5 I-2 J0\nG0 Z5\n"
_ROUND_G3 = "G0 X15 Y5 Z5\nG1 Z-1 F100\nG3 X15 Y5 I-10 J0\nG0 Z5\n"


def test_an_arc_is_judged_from_its_sense_and_the_declared_part_side(tmp_path):
    bore = _program(tmp_path, "M3 S2000\n" + _BORE_G2)
    # Clockwise inside a bore (the part outside the circle): the wall on the
    # cutter's left, conventional under M3; climb under M4.
    assert _gcode.check_arcs(bore, 0.0, [(5.0, 5.0)], part="outside", cut="conventional") == []
    assert [f.detail for f in _gcode.check_arcs(bore, 0.0, [(5.0, 5.0)], part="outside", cut="climb")] == [
        "line 4 G2 about X5.000 Y5.000 to Z-1.000, the part outside it, under M3: conventional, declared climb"
    ]
    m4 = _program(tmp_path, "M4 S2000\n" + _BORE_G2)
    assert _gcode.check_arcs(m4, 0.0, [(5.0, 5.0)], part="outside", cut="climb") == []
    # Anticlockwise round a boss (the part inside): conventional too.
    both = _program(tmp_path, "M3 S2000\n" + _BORE_G2 + _ROUND_G3)
    assert _gcode.check_arcs(both, 0.0, [(5.0, 5.0)], part="inside", cut="conventional", radius=10.0) == []
    assert _gcode.check_arcs(both, 0.0, [(5.0, 5.0)], part="outside", cut="conventional", radius=2.0) == []
    # Unfiltered, both circles are read with one part side: the bore's turns climb.
    assert len(_gcode.check_arcs(both, 0.0, [(5.0, 5.0)], part="inside", cut="conventional")) == 1
    stopped = _program(tmp_path, _BORE_G2)
    assert "spindle stopped" in _gcode.check_arcs(stopped, 0.0, [(5.0, 5.0)], part="outside", cut="conventional")[0].detail
    assert [f.detail for f in _gcode.check_arcs(bore, 0.0, [(6.0, 5.0)], part="outside", cut="conventional")] == [
        "no arc fed below Z0.000 about X6.000 Y5.000"
    ]
    # Selected by sense: each circle judged alone, whatever its radius.
    assert _gcode.check_arcs(both, 0.0, [(5.0, 5.0)], part="inside", cut="conventional", arc="G3") == []
    assert _gcode.check_arcs(both, 0.0, [(5.0, 5.0)], part="outside", cut="conventional", arc="G2") == []
    assert [f.detail for f in _gcode.check_arcs(bore, 0.0, [(5.0, 5.0)], part="inside", cut="climb", arc="G3")] == [
        "no G3 arc fed below Z0.000 about X5.000 Y5.000"
    ]
    for kwargs in (
        {"part": "left", "cut": "climb"},
        {"part": "inside", "cut": "up"},
        {"part": "inside", "cut": "climb", "arc": "G1"},
    ):
        with pytest.raises(ValueError):
            _gcode.check_arcs(bore, 0.0, [(5.0, 5.0)], **kwargs)


def test_outline_passes_run_in_order_after_the_clearing(tmp_path):
    passes = [{"offset": 1.0, "levels": [-1.0]}, {"offset": 1.0, "levels": [-2.0]}]
    # Waste 4 from the bottom edge, cleared +X (the bottom's way) at Z-2.
    clear = "G0 X2 Y-4 Z5\nG1 Z-2 F100\nG1 X8\nG0 Z5\n"
    zone = [{"x": (1.0, 9.0), "levels": [-2.0]}]

    def check(text, clearing=zone):
        program = _program(tmp_path, text + "G0 Z5\n")
        found = _gcode.check_outline(
            program, _OUTLINE, passes, 0.0, clearing=clearing
        )
        return [f.detail for f in found]

    laps = "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _loop(-2.0)
    assert check(clear + laps) == []
    assert any("off every pass offset" in d for d in check(clear + laps, ()))
    late = check(laps + clear)
    assert len(late) == 1 and "cut after a later pass" in late[0]
    swapped = check("G0 X5 Y-1 Z5\n" + _loop(-2.0) + _loop(-1.0))
    assert len(swapped) == 1 and "cut after a later pass" in swapped[0]


def test_a_lead_out_through_cleared_waste_is_not_clearing_after_a_pass(tmp_path):
    passes = [{"offset": 1.0, "levels": [-1.0]}, {"offset": 1.0, "levels": [-2.0]}]
    clear = "G0 X2 Y-4 Z5\nG1 Z-2 F100\nG1 X8\nG0 Z5\n"
    zone = [{"x": (1.0, 9.0), "levels": [-2.0]}]
    # After the last lap, back out from its offset into the cleared waste.
    text = clear + "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _loop(-2.0) + "G1 Y-4\nG0 Z5\n"
    lead = [{"centre": (5.0, -4.0), "radius": 3.0, "levels": [-2.0]}]

    def check(leads=()):
        found = _gcode.check_outline(
            _program(tmp_path, text), _OUTLINE, passes, 0.0, clearing=zone, leads=leads
        )
        return [f.detail for f in found]

    late = check()
    assert len(late) == 1 and "cut after a later pass" in late[0]
    assert check(lead) == []


# One tab on the bottom edge, X4-6: its box spans the edge and the cutter
# centres at offset 1; the part's floor is the deepest level, Z-2.
_TAB = {
    "name": "bottom",
    "x": (4.0, 6.0),
    "y": (-2.0, 0.5),
    "top": -1.5,
    "floor": -2.0,
    "thickness": 0.5,
}


def _tabbed_loop(
    z: float,
    hops: tuple[tuple[float, float, float], ...] = ((4.0, 6.0, -1.5),),
    r: float = 1.0,
) -> str:
    """``_loop`` at depth ``z`` entered at (10, -r) after ``_loop``'s lap,
    lifting to each hop's Z over its X range on the bottom run."""
    nx, ny = _N
    bottom = "".join(f"G1 X{x0}\nG1 Z{hz}\nG1 X{x1}\nG1 Z{z}\n" for x0, x1, hz in hops)
    return (
        f"G1 X10 Y{-r:g} F100\nG1 Z{z}\nG3 X{10 + r:g} Y0 I0 J{r:g}\n"
        f"G1 X{10 + r:g} Y10\nG3 X{10 + r * nx:.4f} Y{10 + r * ny:.4f} I{-r:g} J0\n"
        f"G3 X{-r * nx:.4f} Y{10 + r * ny:.4f} I{-5 - r * nx:.4f} J{-30 - r * ny:.4f}\n"
        f"G3 X{-r:g} Y10 I{r * nx:.4f} J{-r * ny:.4f}\nG1 X{-r:g} Y0\n"
        f"G3 X0 Y{-r:g} I{r:g} J0\n{bottom}G1 X10 Y{-r:g}\n"
    )


def _tabs(tmp_path: Path, deep: str, tabs=(_TAB,)) -> list[str]:
    text = "G0 X5 Y-1 Z5\n" + _loop(-1.0) + deep + "G0 Z5\n"
    return _outline(tmp_path, text, tabs=list(tabs))


def test_a_tab_is_left_standing_at_its_top_over_its_floor(tmp_path):
    assert _tabs(tmp_path, _tabbed_loop(-2.0)) == []
    # The same file with no tab declared: the hop is off the levels and the
    # gap leaves the bottom edge uncut.
    undeclared = _tabs(tmp_path, _tabbed_loop(-2.0), ())
    assert any("off the levels" in d for d in undeclared)
    assert any("uncut at Z-2.000: bottom at X5.000" in d for d in undeclared)


@pytest.mark.parametrize(
    ("fault", "deep", "tab", "found"),
    [
        # Cut straight through: nothing hops, the cutter bites the tab.
        (
            "cut through",
            _loop(-2.0),
            _TAB,
            ["no pass hops it", "cutter centres below tab bottom's top"],
        ),
        # Hops above the top: the hop is off the levels and never at the top.
        (
            "hop high",
            _tabbed_loop(-2.0, ((4.0, 6.0, -1.2),)),
            _TAB,
            ["off the levels", "no pass hops it"],
        ),
        # Hops below the top: a thinner tab than declared.
        (
            "hop low",
            _tabbed_loop(-2.0, ((4.0, 6.0, -1.8),)),
            _TAB,
            ["off the levels", "cutter centres below"],
        ),
        # A second hop where no tab is declared, at the tab's top.
        (
            "stray hop",
            _tabbed_loop(-2.0, ((4.0, 6.0, -1.5), (7.5, 9.5, -1.5))),
            _TAB,
            ["off the levels", "uncut at Z-2.000: bottom at X8.000"],
        ),
        # The recipe's thickness differs from top less floor.
        (
            "thickness",
            _tabbed_loop(-2.0),
            {**_TAB, "thickness": 0.4},
            ["is 0.500 thick, the recipe's 0.400"],
        ),
        # No level reaches the floor: the part never breaks free elsewhere.
        (
            "floor",
            _tabbed_loop(-2.0),
            {**_TAB, "floor": -2.5, "thickness": 1.0},
            ["no level reaches its floor Z-2.500"],
        ),
        # The box beside the path holds no outline and is never hopped.
        (
            "off the outline",
            _tabbed_loop(-2.0),
            {**_TAB, "y": (-5.0, -3.0)},
            ["its box holds no outline", "no pass hops it", "off the levels"],
        ),
        # The box at X2-3.5, the hop at X4-6: the cut runs through the box.
        (
            "moved",
            _tabbed_loop(-2.0),
            {**_TAB, "x": (2.0, 3.5)},
            ["no pass hops it", "cutter centres below", "off the levels"],
        ),
        # A plunge to depth inside the box between two hops.
        (
            "plunge",
            _tabbed_loop(-2.0, ((4.0, 5.0, -1.5), (5.0, 6.0, -1.5))),
            _TAB,
            ["cutter centres below tab bottom's top"],
        ),
        # The drop to depth comes 0.1 mm inside the box's exit edge.
        (
            "early drop",
            _tabbed_loop(-2.0, ((4.0, 5.9, -1.5),)),
            _TAB,
            ["cutter centres below tab bottom's top"],
        ),
    ],
)
def test_a_tab_fault_is_caught(tmp_path, fault, deep, tab, found):
    details = _tabs(tmp_path, deep, (tab,))
    for text in found:
        assert any(text in d for d in details), (fault, text, details)


def test_every_declared_tab_must_stand(tmp_path):
    second = {**_TAB, "name": "right", "x": (10.5, 11.5), "y": (3.0, 5.0)}
    details = _tabs(tmp_path, _tabbed_loop(-2.0), (_TAB, second))
    assert any("tab right: no pass hops it" in d for d in details)
    assert any("cutter centres below tab right's top" in d for d in details)
    assert not any("tab bottom" in d for d in details)


@pytest.mark.parametrize(
    ("box_y", "found"),
    [
        # The box spans both passes' paths and both hop it.
        ((-2.5, 0.5), []),
        # The box spans only the finishing path: the roughing pass, offset 2,
        # cuts across the tab outside the box and never hops it.
        ((-1.5, 0.5), ["tab bottom: the offset-2.000 pass, cut below its top"]),
    ],
)
def test_every_pass_must_hop_the_tab(tmp_path, box_y, found):
    passes = [{"offset": 2.0, "levels": [-2.0]}, {"offset": 1.0, "levels": [-2.0]}]
    if box_y[0] < -2.0:
        rough = "G0 X10 Y-2 Z5\n" + _tabbed_loop(-2.0, r=2.0)
    else:
        rough = "G0 X5 Y-2 Z5\n" + _loop(-2.0, r=2.0)
    finish = "G0 Z5\nG0 X10 Y-1\n" + _tabbed_loop(-2.0) + "G0 Z5\n"
    program = _program(tmp_path, rough + finish)
    tab = {**_TAB, "y": box_y}
    checked = _gcode.check_outline(program, _OUTLINE, passes, 0.0, tabs=[tab])
    details = [f.detail for f in checked]
    assert len(details) == len(found), details
    for text in found:
        assert any(text in d for d in details), (text, details)


def test_a_tab_hop_passes_when_another_pass_or_clearing_shares_the_tab_top_level(tmp_path):
    # #3295: roughing pass R (offset 2, levels [-1, -2]) hops at Z-1.5 while
    # finishing pass F (offset 1, levels [-1.5, -2]) has a level at Z-1.5.
    passes = [
        {"offset": 2.0, "levels": [-1.0, -2.0]},
        {"offset": 1.0, "levels": [-1.5, -2.0]},
    ]
    tab = {**_TAB, "y": (-2.5, 0.5)}
    rough = "G0 X5 Y-2 Z5\n" + _loop(-1.0, r=2.0) + _tabbed_loop(-2.0, r=2.0)
    finish = "G0 Z5\nG0 X5 Y-1\n" + _loop(-1.5, r=1.0) + _tabbed_loop(-2.0, r=1.0) + "G0 Z5\n"
    assert _gcode.check_outline(_program(tmp_path, rough + finish), _OUTLINE, passes, 0.0, tabs=[tab]) == []

    # Same when only a clearing zone has a level equal to the tab top.
    clear = "G0 X2 Y-4 Z5\nG1 Z-1.5 F100\nG1 X8\nG0 Z5\n"
    zone = [{"x": (1.0, 9.0), "levels": [-1.5]}]
    one = "G0 X5 Y-1 Z5\n" + _loop(-1.0) + _tabbed_loop(-2.0) + "G0 Z5\n"
    assert _gcode.check_outline(_program(tmp_path, clear + one), _OUTLINE, _ONE_PASS["passes"], 0.0, clearing=zone, tabs=[_TAB]) == []

    # Two passes sharing one offset: pass 0 at Z-1.5, pass 1 at Z-2 hopping at Z-1.5.
    same_offset = [{"offset": 1.0, "levels": [-1.5]}, {"offset": 1.0, "levels": [-2.0]}]
    two_same = "G0 X5 Y-1 Z5\n" + _loop(-1.5) + _tabbed_loop(-2.0) + "G0 Z5\n"
    assert _gcode.check_outline(_program(tmp_path, two_same), _OUTLINE, same_offset, 0.0, tabs=[_TAB]) == []

    # Two passes sharing one offset where earlier pass 0 (Z-2) hops at Z-1.5,
    # while later pass 1 has a level at Z-1.5 and Z-2. Pass 0's hop must stay a
    # hop (not advance stage to pass 1 and trigger false `late` findings on pass 0).
    same_offset_later = [
        {"offset": 1.0, "levels": [-2.0]},
        {"offset": 1.0, "levels": [-1.5, -2.0]},
    ]
    two_same_later = (
        "G0 X10 Y-1 Z5\n"
        + _tabbed_loop(-2.0)
        + "G0 Z5\nG0 X5 Y-1\n"
        + _loop(-1.5)
        + "G0 Z5\nG0 X10 Y-1\n"
        + _tabbed_loop(-2.0)
        + "G0 Z5\n"
    )
    assert _gcode.check_outline(_program(tmp_path, two_same_later), _OUTLINE, same_offset_later, 0.0, tabs=[_TAB]) == []
    # And if pass 1 skips the Z-1.5 level, pass 0's hop must not satisfy pass 1's coverage.
    no_pass1_at_tab = (
        "G0 X10 Y-1 Z5\n"
        + _tabbed_loop(-2.0)
        + "G0 Z5\nG0 X10 Y-1\n"
        + _tabbed_loop(-2.0)
        + "G0 Z5\n"
    )
    missing_pass1 = [
        f.detail
        for f in _gcode.check_outline(_program(tmp_path, no_pass1_at_tab), _OUTLINE, same_offset_later, 0.0, tabs=[_TAB])
    ]
    assert any("Z-1.500" in d for d in missing_pass1), missing_pass1

    # A hop off every pass offset inside the tab box at Z-1.5 is still stray.
    stray_hop = rough.replace("G1 X4.0\nG1 Z-1.5\nG1 X6.0\nG1 Z-2.0", "G1 X4.0\nG1 Y-1.5\nG1 Z-1.5\nG1 X6.0\nG1 Y-2\nG1 Z-2.0")
    found = [f.detail for f in _gcode.check_outline(_program(tmp_path, stray_hop + finish), _OUTLINE, passes, 0.0, tabs=[tab])]
    assert any("off every pass offset" in d for d in found), found


def test_cleared_waste_is_swept_at_depth(tmp_path):
    program = _program(tmp_path, "G0 X0 Y-4 Z5\nG1 Z-2 F100\nG1 X10\nG0 Z5\n")
    assert _gcode.check_cleared(program, [(5.0, -4.5), (10.0, -3.0)], 1.0, -2.0) == []
    found = _gcode.check_cleared(program, [(5.0, -5.5), (5.0, -4.0)], 1.0, -2.0)
    assert [f.detail for f in found] == [
        "1 points no cut at Z-2.000 clears: X5.000 Y-5.500"
    ]
    assert _gcode.check_cleared(program, [(5.0, -4.0)], 1.0, -1.0) != []


def test_keep_out_catches_the_cutter_entering_a_fixture_below_its_top(tmp_path):
    fence = {"name": "fence", "x": (0.0, 10.0), "y": (0.0, 5.0), "z_top": 2.0}
    flange = {"name": "flange", "centre": (20.0, -5.0), "radius": 3.0, "z_top": 6.0}

    def hits(text):
        found = _gcode.check_keep_out(
            _program(tmp_path, text), 1.0, boxes=[fence], circles=[flange]
        )
        return [f.detail.split(" into ")[1].split(":")[0] for f in found]

    # Beside the fence and the flange by more than the cutter radius, then
    # over both above their tops.
    clear = (
        "G0 X5 Y-2 Z5\nG1 Z1 F100\nG1 X12\nG0 Z7\nG0 X15 Y-9.5\nG1 Z1\nG1 X25\n"
        "G0 Z7\nG0 X20 Y-5\nG0 X5 Y2\n"
    )
    assert hits(clear) == []
    assert hits("G0 X5 Y-0.5 Z5\nG0 Z1\nG1 X6 F100\n") == ["fence"]
    assert hits("G0 X20 Y-1.5 Z7\nG0 Z5\n") == ["flange"]


def test_keep_out_band_catches_a_tool_part_crossing_an_overhang(tmp_path):
    # A plate overhanging its support from Z0 to Z6: a part of the tool
    # under it misses it, one through its band does not.
    ledge = {"name": "ledge", "x": (0.0, 10.0), "y": (0.0, 5.0), "z_top": 6.0, "z_bottom": 0.0}

    def hits(text):
        found = _gcode.check_keep_out(_program(tmp_path, text), 1.0, boxes=[ledge])
        return [f.detail.split(" into ")[1].split(":")[0] for f in found]

    assert hits("G0 X5 Y-5 Z-3\nG1 Y2 F100\nG0 Z-3\nG1 Y-5\nG0 Z8\nG0 Y2\n") == []
    assert hits("G0 X5 Y-5 Z3\nG1 Y2 F100\n") == ["ledge"]
    # Straight down through the band, no sampled point inside it.
    assert hits("G0 X5 Y2 Z8\nG0 Z-3\n") == ["ledge"]
    # A steep diagonal through the band, in reach at its start, out at its end.
    assert hits("G0 X5 Y5.8 Z8\nG0 Y6.05 Z-3\n") == ["ledge"]


def test_a_reamer_must_pass_by_its_recorded_chamfer_plus_the_margin():
    plan = {
        "tools": [
            {"id": "pin", "ref": "reamer-0775"},
            {"id": "new", "ref": "reamer-9999"},
            {"id": "adj", "ref": "reamers-adjustable-lms-5948"},
        ]
    }
    # W.C. Chapman's .0070 in chamfer for a .0775 reamer, plus 0.25 mm.
    assert cam_nc.ream_full_diameter_past_min_mm(plan, "pin") == pytest.approx(0.4278)
    with pytest.raises(ValueError, match="reamer-9999: no end chamfer recorded"):
        cam_nc.ream_full_diameter_past_min_mm(plan, "new")
    # The adjustable hand set is exempt (hand reamed only), so no recipe may
    # ream a programmed through hole with it.
    with pytest.raises(ValueError, match="reams no through hole: a hand-type"):
        cam_nc.ream_full_diameter_past_min_mm(plan, "adj")


def test_a_reamers_flat_end_must_not_pass_its_pre_drills_full_diameter_in_solid():
    clear = cam_nc.ream_end_face_clear
    # main's pd-transgear-arm-plate-01-holes before #3696: the reamer to Z-1.0, the 27/64 full to Z-0.5,
    # the spoil block solid straight under face A (Z0).
    with pytest.raises(
        ValueError, match=r"k: its flat end goes past .* \(Z-0.500\) to Z-1.000"
    ):
        clear("k", -1.0, -0.5, 0.0, 0.0)
    # With the 27/64 full to Z-2.0 (#3696): clear.
    clear("k", -1.5, -2.0, 0.0, 0.0)
    # Air under the part: the end may run past the drill's full diameter, but
    # only when that is past the far face.
    clear("k", -1.0, -0.5, 0.0, -math.inf)
    with pytest.raises(ValueError, match="k: its flat end"):
        clear("k", 0.5, 1.0, 0.0, -math.inf)
    # A gap, then a fixture: solid again below Z-3.0.
    clear("k", -2.9, -0.5, 0.0, -3.0)
    with pytest.raises(ValueError, match="k: its flat end"):
        clear("k", -3.1, -0.5, 0.0, -3.0)
    # Blind: the part is solid all the way down; the end may reach the drill's
    # full diameter and no further.
    clear("k", -1.0, -1.0, -math.inf, -math.inf)
    with pytest.raises(ValueError, match="k: its flat end"):
        clear("k", -1.05, -1.0, -math.inf, -math.inf)


_JAW = {"name": "fixed jaw", "x": (0.0, 20.0), "y": (0.0, 25.4), "z_top": 6.0}


def test_jaw_clearance_floor_passes_a_cutter_clear_of_the_jaw(tmp_path):
    # A 1/2 in end mill's pass past the jaw face, 1.2 mm over the jaw's top.
    program = _program(tmp_path, "G0 X5 Y-10 Z12\nG0 Z7.2\nG1 Y3 F500\nG0 Z12\n")
    assert _gcode.check_keep_out(program, 6.35, boxes=[_JAW], clearance=1.0) == []


def test_jaw_clearance_floor_catches_a_cutter_0_5_mm_over_the_jaw(tmp_path):
    program = _program(tmp_path, "G0 X5 Y-10 Z12\nG0 Z6.5\nG1 Y3 F500\nG0 Z12\n")
    found = _gcode.check_keep_out(program, 6.35, boxes=[_JAW], clearance=1.0)
    assert [(f.program, f.check) for f in found] == [("p.nc", "jaw_clearance")]
    assert "least 0.500 mm (0.020 in) at line 3" in found[0].detail
    # Without the floor the same pass is clear: it never goes below the top.
    assert _gcode.check_keep_out(program, 6.35, boxes=[_JAW]) == []
    # Supports beside the jaw and stock between the jaws are not jaws.
    for name in ("fixed-jaw parallel", "fixed-jaw stack", "the bars between the jaws", "vise bed"):
        assert not _gcode.is_jaw_shape(name), name
        other = {**_JAW, "name": name}
        assert _gcode.check_keep_out(program, 6.35, boxes=[other], clearance=1.0) == []
    for name in ("moving jaw", "jaw", "toe clamp"):
        assert _gcode.is_jaw_shape(name), name


# A step clamp on the part's top (Z10), toe to stud across X20-30, and a
# 1/4 in end mill 20 out of a holder 20 across.
_CLAMP = {"name": "a step clamp", "x": (20.0, 30.0), "y": (-5.0, 5.0), "z": (10.0, 30.0)}
_TOOL = {"radius": 3.175, "reach": 20.0, "holder_radius": 10.0}


def _fixture_hits(tmp_path, text, **kwargs):
    found = _gcode.check_fixtures(_program(tmp_path, text), [_TOOL], [_CLAMP], **kwargs)
    return {(f.check, f.detail.split(" into ")[0].split(" ", 1)[1] if f.check == "fixture" else "") for f in found}


def test_fixtures_pass_a_file_that_keeps_off_the_clamp(tmp_path):
    # A row beside the clamp past the holder's reach, then rapids over it
    # 1.5 above its top.
    text = "G0 Z50\nG0 X0 Y20\nG0 Z15\nG1 Z5 F500\nG1 X40\nG0 Z31.5\nG0 X0 Y0\nG0 X40\n"
    assert _fixture_hits(tmp_path, text, clearance=1.0) == set()


def test_fixtures_catch_a_row_a_rapid_and_a_holder_into_the_clamp(tmp_path):
    # A facing row at Z12 run on past the part through the clamp's stud.
    assert _fixture_hits(tmp_path, "G0 Z50\nG0 X0 Y0\nG0 Z15\nG1 Z12 F500\nG1 X40\n") == {("fixture", "cut: cutter")}
    # A rapid from one end to the other under the clamp's top.
    assert _fixture_hits(tmp_path, "G0 Z50\nG0 X0 Y0\nG0 Z25\nG0 X40\n") == {("fixture", "rapid: cutter")}
    # A hole beside the clamp: the cutter misses it, its holder comes down onto it.
    assert _fixture_hits(tmp_path, "G0 Z50\nG0 X12 Y0\nG1 Z0 F100\nG1 Z50\n") == {("fixture", "cut: holder")}


def test_fixtures_floor_catches_a_cutter_skimming_the_clamp(tmp_path):
    # Over its top by .5, and beside its side by .5 below the top.
    for text in ("G0 Z50\nG0 X0 Y0\nG0 Z30.5\nG0 X40\n", "G0 Z50\nG0 X0 Y8.675\nG0 Z15\nG1 Z12 F500\nG1 X40\n"):
        assert _fixture_hits(tmp_path, text, clearance=1.0) == {("fixture_clearance", "")}, text
        assert _fixture_hits(tmp_path, text) == set(), text


def test_fixtures_report_an_overlap_once_and_see_the_quill_collar(tmp_path):
    # Straight down into the clamp: the cutter and the holder are both in
    # it; one finding, no clearance finding for the holder inside it.
    assert _fixture_hits(tmp_path, "G0 Z50\nG0 X25 Y0\nG1 Z5 F100\nG1 Z50\n", clearance=1.0) == {("fixture", "cut: cutter")}
    # A hole 20 off the clamp: the holder (10) clears it, a collar 25 round
    # from 30 over the point comes down on it; 30 off, all clear.
    tool = [{**_TOOL, "collar": [25.0, 30.0]}]
    for x, found in ((0.0, {"cut: collar"}), (-10.0, set())):
        program = _program(tmp_path, f"G0 Z50\nG0 X{x} Y0\nG1 Z-5 F100\nG1 Z50\n")
        assert {f.detail.split(" into ")[0].split(" ", 1)[1] for f in _gcode.check_fixtures(program, tool, [_CLAMP])} == found, x


def test_fixtures_vise_places_jaws_and_parallels(tmp_path):
    vise = {"jaw_width": 150.0, "jaw_height": 40.0, "across": 30.0, "parallel_height": 12.7,
            "parallel_length": 152.4, "parallel_thickness": 3.175}
    tool = [{**_TOOL, "reach": 40.0}]
    # Through the part 1 below the parallels' top, over the fixed-jaw parallel.
    program = _program(tmp_path, "G0 Z50\nG0 X0 Y-5\nG0 Z5\nG1 Z-1 F100\nG1 X20\nG1 Z50\n")
    found = _gcode.check_fixtures(program, tool, vise=vise)
    assert {f.detail.split(" into ")[1].split(":")[0] for f in found} == {"the fixed-jaw parallel"}


def _support(**kwargs):
    return {"name": "a parallel", "x": (-60.0, 60.0), "y": (-1.0, 1.0), "top": 10.0, "plane": 10.0, "along": 0,
            "min_contact_mm": 6.35, **kwargs}


def test_supports_pass_a_face_left_whole_between_two_cuts(tmp_path):
    # Two passes 2 deep across the support at X±40: it still bears at Z10
    # between and beyond them.
    program = _program(tmp_path, "G0 Z50\nG0 X-40 Y-20\nG0 Z12\nG1 Z8 F500\nG1 Y20\nG1 X40\nG1 Y-20\n")
    assert _gcode.check_supports(program, [{"radius": 3.175, "shape": "flat"}], [_support()]) == []


def test_supports_catch_a_part_that_drops_or_rocks(tmp_path):
    tool = [{"radius": 3.175, "shape": "flat"}]
    # Cut along the whole support: the part drops 2 onto the cut face.
    across = _program(tmp_path, "G0 Z50\nG0 X-70 Y0\nG0 Z12\nG1 Z8 F500\nG1 X70\n")
    found = _gcode.check_supports(across, tool, [_support()])
    assert [f.check for f in found] == ["support"]
    assert "drops 2.000 mm" in found[0].detail
    # Cut past one end: it seats at Z10 on the low half alone.
    one_end = _program(tmp_path, "G0 Z50\nG0 X-40 Y0\nG0 Z12\nG1 Z8 F500\nG1 X70\n")
    found = _gcode.check_supports(one_end, tool, [_support()])
    assert [f.detail.split(": ", 1)[1].split(",")[0] for f in found] == [
        "the part bears on 0.00 mm of the support's high half"
    ]
    # A ball leaves a cusp, not a floor: beside its centre the face stands
    # above the pass's Z8.
    found = _gcode.check_supports(across, [{"radius": 3.175, "shape": "ball"}], [_support(y=(1.5, 2.0))])
    assert "drops" in found[0].detail and "drops 2.000" not in found[0].detail


# Every keep-out shape name the posted recipes declare with "jaw", "clamp" or
# "strap" in it (census of every cam.py's keep_out checks, 2026-11-25; the
# arbor recipes' per-part copies once, with their part). The jaws, clamps and
# straps keep the floor; the supports, the vise body and the stock do not.
_FLEET_JAWS = (
    "fixed jaw",
    "moving jaw",
    "fixed jaw (the arbor's body above the saw)",
    "moving jaw (the arbor's cap below the saw, proved in air)",
    "fixed jaw (the arbor's cap and screw below the saw)",
    "moving jaw (the cap's screw head)",
    "left clamp",
    "middle clamp",
    "waste clamp",
    "left step clamps",
    "right step clamps",
    "step clamp 1",
    "step clamp 4",
    "plate strap left",
    "plate strap right",
    "remainder strap left",
    "remainder strap right",
)
_FLEET_NOT_JAWS = (
    "fixed-jaw parallel",
    "fixed-jaw parallels",
    "moving-jaw parallel",
    "moving-jaw parallels",
    "fixed-jaw stack",
    "moving-jaw stack",
    "moving-jaw stack (the arbor's body above the saw)",
    "fixed-jaw stack (the arbor's cap and screw below the saw, proved in air)",
    "stack at the fixed jaw",
    "stacks at the fixed jaw",
    "stacks at the moving jaw",
    "the bars between the jaws",
    "the bars between the jaws (the cap's screw head)",
    "the vise past the plate",
    "the vise past the plate (the arbor's body above the saw)",
    "vise bed",
    "plate block left",
    "remainder block right",
)


@pytest.mark.parametrize("name", _FLEET_JAWS)
def test_every_fleet_jaw_clamp_and_strap_keeps_the_floor(name):
    assert _gcode.is_jaw_shape(name)


@pytest.mark.parametrize("name", _FLEET_NOT_JAWS)
def test_fleet_supports_vise_body_and_stock_do_not(name):
    assert not _gcode.is_jaw_shape(name)


def test_verify_applies_the_shop_floor_and_reads_the_known_list(tmp_path):
    assert cam_nc.jaw_clearance_min_mm() == 1.0
    (tmp_path / "A1.nc").write_text(_inches("G0 X5 Y-10 Z12\nG0 Z6.5\nG1 Y3 F500\nG0 Z12\n"), encoding="utf-8")
    (tmp_path / "B1.nc").write_text(_inches("G0 X5 Y-10 Z12\nG0 Z7.2\nG1 Y3 F500\nG0 Z12\n"), encoding="utf-8")
    checks = [
        (name, "keep_out", {"radius": 6.35, "boxes": [_JAW]}) for name in ("A1", "B1")
    ]
    # Unlisted: the 0.5 mm pass fails.
    found = cam_nc.verify(checks, tmp_path, known={})
    assert [(f.program, f.check) for f in found] == [("A1.nc", "jaw_clearance")]
    # Listed: reported as known, not returned.
    assert cam_nc.verify(checks, tmp_path, known={"A1.nc": "#3607"}) == []
    # Listed but clear: the entry is stale and fails.
    stale = cam_nc.verify(checks, tmp_path, known={"A1.nc": "#3607", "B1.nc": "#3607"})
    assert [(f.program, f.check) for f in stale] == [("B1.nc", "jaw_clearance")]
    assert "remove its entry" in stale[0].detail
    # A recipe may raise the floor, never lower it.
    raised = [("B1", "keep_out", {"radius": 6.35, "boxes": [_JAW], "clearance": 1.5})]
    assert [f.check for f in cam_nc.verify(raised, tmp_path, known={})] == ["jaw_clearance"]
    lowered = [("B1", "keep_out", {"radius": 6.35, "boxes": [_JAW], "clearance": 0.5})]
    with pytest.raises(ValueError, match="under the shop floor"):
        cam_nc.verify(lowered, tmp_path, known={})


def test_no_posted_file_is_known_under_the_jaw_floor():
    assert cam_nc.KNOWN_JAW_CLEARANCE_VIOLATIONS == {}


# Rule T-grip in the column clamp's lying setups' frame: Z0 the parallels'
# top, the 0.730 in blank between the PM 6 in vise's jaws (1.7695 in over the
# bed) at Y -19.05..0, a 1/2 in end mill.
_IN = 25.4
_VISE_JAW_H = 1.7695 * _IN
_OWNED = [h * _IN / 8 for h in range(4, 14)]
_GRIP_JAWS = [
    {"name": "fixed jaw", "x": (-80.0, 80.0), "y": (0.0, 25.4)},
    {"name": "moving jaw", "x": (-80.0, 80.0), "y": (-44.45, -19.05)},
]


def _jaws_at(top: float) -> list[dict]:
    return [{**jaw, "z_top": top} for jaw in _GRIP_JAWS]


def test_jaw_reach_reads_the_lowest_cut_at_the_jaws_not_a_pocket_or_a_drill(tmp_path):
    jaws = [{"x": j["x"], "y": j["y"]} for j in _GRIP_JAWS]
    milled = _program(tmp_path, (
        "G0 X-60 Y-10 Z10\nG1 Z7 F300\nG1 X60\nG0 Z10\n"  # the middle pass: its edge 2.7 off the nearer jaw
        "G0 X-60 Y-3\nG1 Z7.5\nG1 X60\nG0 Z10\n"  # along the fixed jaw: over it
        "G0 X0 Y-10\nG1 Z2\nG1 X5\nG0 Z10\n"  # a pocket inside the part
    ))
    reach = _gcode.jaw_reach(milled, 6.35, jaws, 1.0)
    # The plunge beside the fixed jaw (line 6) is the first point that low.
    assert reach.milled and reach.cut_z == pytest.approx(7.5) and reach.cut_line == 6
    assert reach.low_z == pytest.approx(2.0)
    # Within the floor of a jaw in plan counts; past it does not.
    near = _program(tmp_path, "G0 X-60 Y-7 Z10\nG1 Z7 F300\nG1 X60\nG0 Z10\n")
    assert _gcode.jaw_reach(near, 6.35, jaws, 1.0).cut_z == pytest.approx(7.0)
    off = _program(tmp_path, "G0 X-60 Y-7.5 Z10\nG1 Z7 F300\nG1 X60\nG0 Z10\n")
    assert _gcode.jaw_reach(off, 6.35, jaws, 1.0).cut_z is None
    drilled = _program(tmp_path, "G0 X0 Y-10 Z10\nG1 Z-3 F100\nG0 Z10\n")
    reach = _gcode.jaw_reach(drilled, 2.4, jaws, 1.0)
    assert not reach.milled and reach.cut_z is None and reach.low_z == pytest.approx(-3.0)


@pytest.mark.parametrize(
    ("cut_in", "now_in", "pick_in", "air_in"),
    [
        # The column clamp (owner, 2026-12-12): the skims to .730 and the
        # top to .630 on 1-1/2 in parallels go to 1-1/4 and 1-3/8.
        (0.730, 1.5, 1.25, 0.2105),
        (0.630, 1.5, 1.375, 0.2355),
        # Too low today: the rule raises it to the first height past 1/8.
        (0.730, 1.0, 1.25, 0.2105),
        # Exactly 1/8 is enough.
        (0.6445, 1.5, 1.25, 0.125),
    ],
)
def test_t_grip_picks_the_shortest_owned_parallel_leaving_an_eighth_over_the_jaws(cut_in, now_in, pick_in, air_in):
    now = now_in * _IN
    stickout = cut_in * _IN - (_VISE_JAW_H - now)
    choice = _cam_fixtures.choose_parallel(_OWNED, now, stickout, stickout_min=3.175, jaw_height=_VISE_JAW_H)
    assert choice.height == pytest.approx(pick_in * _IN)
    assert choice.stickout / _IN == pytest.approx(air_in, abs=5e-5)


def test_t_grip_keeps_the_bed_floor_and_the_grip_limits_or_says_why_not():
    now = 1.5 * _IN
    stickout = 0.730 * _IN - (_VISE_JAW_H - now)
    pick = dict(stickout_min=3.175, jaw_height=_VISE_JAW_H, floor=1.0)
    # A drill 0.4 mm over the bed on 1-1/2 in parallels needs 0.6 mm more:
    # 1-1/4 in would drop the bed 1/4 in nearer it.
    assert _cam_fixtures.choose_parallel(_OWNED, now, stickout, bed_air=0.4, **pick).height == pytest.approx(1.625 * _IN)
    # A part that needs more grip than the picked parallels leave.
    short = _cam_fixtures.choose_parallel(_OWNED, now, stickout, grip_needed=0.6 * _IN, **pick)
    assert short.height is None and "grip the part 13.195 mm" in short.reason
    # A cut no owned parallel stands an eighth over the jaws.
    deep = _cam_fixtures.choose_parallel(_OWNED, now, -20.0, **pick)
    assert deep.height is None and "tallest owned parallels (1.6250 in)" in deep.reason


def test_t_grip_keeps_a_part_on_the_bed_when_no_parallel_leaves_less_air():
    pick = dict(stickout_min=3.175, jaw_height=_VISE_JAW_H)
    # On the bed the cut stands .200 over the jaws: every parallel adds air.
    on_bed = _cam_fixtures.choose_parallel(_OWNED, 0.0, 0.200 * _IN, **pick)
    assert on_bed.height == 0.0 and on_bed.stickout / _IN == pytest.approx(0.200)
    # .050 is too little; the shortest owned parallel (1/2 in) is the pick.
    raised = _cam_fixtures.choose_parallel(_OWNED, 0.0, 0.050 * _IN, **pick)
    assert raised.height == pytest.approx(0.5 * _IN) and raised.stickout / _IN == pytest.approx(0.550)


def test_the_tap_stack_ceiling_floors_to_hundredths_of_an_inch():
    shop = {"machines": {"pm-30mv": {"spindle_to_table_mm": [62.484, 431.8]}},
            "limits": {"tool_change_clearance_mm": 25.0}}
    # #3422's hand sum: 431.8 - 25 - 73.3044 - 25.4 - 12.7 - 6.3 = 289.0956, floored to 11.38 in.
    assert _cam_fixtures.tap_stack_max_mm(shop, 73.3044 + 25.4 + 12.7, 6.3) == pytest.approx(289.052)
    # A stack landing on a hundredth keeps it through float noise; a hair less drops one.
    assert _cam_fixtures.tap_stack_max_mm(shop, 116.478, 0.0) == pytest.approx(11.43 * _IN)
    assert _cam_fixtures.tap_stack_max_mm(shop, 116.479, 0.0) == pytest.approx(11.42 * _IN)


def test_jaw_reach_ignores_an_end_past_the_jaws_but_records_milling_between_them(tmp_path):
    jaws = [{"x": j["x"], "y": j["y"]} for j in _GRIP_JAWS]
    # Facing an end that overhangs the jaws' X -80..80 at Z 1, then a pocket
    # to Z 2 between them: neither is a cut at the jaws.
    nc = _program(tmp_path, (
        "G0 X95 Y-30 Z10\nG1 Z1 F300\nG1 Y10\nG0 Z10\n"
        "G0 X0 Y-10\nG1 Z2\nG1 X5\nG0 Z10\n"
    ))
    reach = _gcode.jaw_reach(nc, 6.35, jaws, 1.0)
    assert reach.milled and reach.cut_z is None
    assert reach.milled_z == pytest.approx(2.0)


def test_jaw_reach_counts_a_cutter_over_a_jaw_end_and_a_full_circle(tmp_path):
    jaws = [{"x": j["x"], "y": j["y"]} for j in _GRIP_JAWS]
    # Centre 3 mm past the jaws' end, 1/2 in end mill: its edge is over the
    # fixed jaw's top.
    past = _program(tmp_path, "G0 X83 Y-25 Z20\nG1 Z14 F300\nG1 Y5\nG0 Z20\n")
    assert _gcode.jaw_reach(past, 6.35, jaws, 1.0).cut_z == pytest.approx(14.0)
    # A full circle whose edge passes 0.375 mm off the moving jaw's face, no
    # straight feed in plan.
    circle = _program(tmp_path, "G0 X0 Y-15.5 Z10\nG1 Z8 F300\nG2 X0 Y-15.5 I0 J5\nG0 Z10\n")
    reach = _gcode.jaw_reach(circle, 3.175, jaws, 1.0)
    assert reach.milled and reach.cut_z == pytest.approx(8.0)


def test_the_grip_report_reads_a_fixtures_vise_and_ignores_a_keep_out_radius_off_the_jaws(tmp_path):
    # A skim to .730 over the jaws on 1-1/4 in parallels: the rule's pick.
    (tmp_path / "P1.nc").write_text(_inches(
        f"G0 X-60 Y-25 Z25\nG1 Z{0.730 * _IN:.4f} F300\nG1 Y6\nG0 Z25\n"
    ), encoding="utf-8")
    vise = {"jaw_width": 152.4, "jaw_height": _VISE_JAW_H, "across": 19.05, "parallel_height": 1.25 * _IN,
            "parallel_length": 152.4, "parallel_thickness": 3.175}
    checks = [
        # An arbor cap's keep-out with a far smaller radius must not stand in
        # for the end mill.
        ("P1", "keep_out", {"radius": 0.5, "boxes": [{"name": "arbor cap", "x": (-5, 5), "y": (-5, 5), "z_top": 0.0}]}),
        ("P1", "fixtures", {"tools": [{"radius": 6.35, "reach": 30.0, "holder_radius": 15.0}], "vise": vise}),
    ]
    plan = {"setups": [{"title": "Skim", "programs": ["P1"], "vise_hold": {"parallel_height_mm": 1.25 * _IN}}]}
    shop = {"workholding": {"vise-pm-6": {"jaw_height_mm": _VISE_JAW_H}}, "limits": {}}
    report = cam_nc.grip_report(checks, tmp_path, plan, shop, ["P1"])
    (section,) = report["sections"]
    assert section["stickout_mm"] / _IN == pytest.approx(0.2105, abs=5e-5)
    assert [r["status"] for r in report["setups"]] == ["ok"]


def test_a_parallel_raised_for_the_bed_floor_is_not_called_more_grip(tmp_path):
    # The skim clears the jaws on 1-1/4 in; a drill 0.75 mm over the bed
    # needs the next height up for the 1 mm floor.
    (tmp_path / "P1.nc").write_text(_inches(
        f"G0 X-60 Y-25 Z25\nG1 Z{0.730 * _IN:.4f} F300\nG1 Y6\nG0 Z25\n"
    ), encoding="utf-8")
    (tmp_path / "P2.nc").write_text(_inches("G0 X0 Y-10 Z25\nG1 Z-31 F100\nG0 Z25\n"), encoding="utf-8")
    top = _VISE_JAW_H - 1.25 * _IN
    checks = [(name, "keep_out", {"radius": 3.0, "boxes": _jaws_at(top)}) for name in ("P1", "P2")]
    plan = {"setups": [{"title": "Skim, drill", "programs": ["P1", "P2"], "vise_hold": {"parallel_height_mm": 1.25 * _IN}}]}
    shop = {"workholding": {"vise-pm-6": {"jaw_height_mm": _VISE_JAW_H}}, "limits": {}}
    (row,) = cam_nc.grip_report(checks, tmp_path, plan, shop, ["P1", "P2"])["setups"]
    assert (row["status"], row["suggested_mm"]) == ("too near the bed", pytest.approx(1.375 * _IN))


def test_the_grip_report_binds_a_family_setup_s_parallels_to_its_part(tmp_path):
    (tmp_path / "P1.nc").write_text(_inches(
        f"G0 X-60 Y-25 Z25\nG1 Z{0.730 * _IN:.4f} F300\nG1 Y6\nG0 Z25\n"
    ), encoding="utf-8")
    checks = [("P1", "keep_out", {"radius": 6.35, "boxes": _jaws_at(_VISE_JAW_H - 1.25 * _IN)})]
    plan = {
        "parameters": {"riser_height_mm": 1.5 * _IN},
        "parts": [{"id": "front", "parameters": {"riser_height_mm": 1.25 * _IN}}, {"id": "back", "parameters": {}}],
        "setups": [{"title": "Front face", "part": "front", "programs": ["P1"],
                    "vise_hold": {"parallel_height_mm": "{{process.riser_height_mm}}"}}],
    }
    shop = {"workholding": {"vise-pm-6": {"jaw_height_mm": _VISE_JAW_H}}, "limits": {}}
    (row,) = cam_nc.grip_report(checks, tmp_path, plan, shop, ["P1"])["setups"]
    assert (row["parallel_now_mm"], row["status"]) == (pytest.approx(1.25 * _IN), "ok")


def _grip_setup(tmp_path, parallel_in: float, *, cut_in: float = 0.730):
    """A face skim to ``cut_in`` passing over both jaws, posted as P1, in a
    one-setup plan on ``parallel_in`` parallels."""
    (tmp_path / "P1.nc").write_text(_inches(
        f"G0 X-60 Y-25 Z25\nG1 Z{cut_in * _IN:.4f} F300\nG1 Y6\nG0 Z25\n"
    ), encoding="utf-8")
    top = _VISE_JAW_H - parallel_in * _IN
    checks = [("P1", "keep_out", {"radius": 6.35, "boxes": _jaws_at(top)})]
    plan = {"parameters": {"height_mm": 19.05}, "setups": [{"id": "saw", "title": "Saw"}, {
        "id": "skim", "title": "Skim", "programs": ["P1"],
        "vise_hold": {"parallel_height_mm": parallel_in * _IN, "part_height_mm": "{{process.height_mm}}"},
    }]}
    shop = {"workholding": {"vise-pm-6": {"jaw_height_mm": _VISE_JAW_H}},
            "limits": {"vise_grip_min_mm": 6.0, "vise_grip_fraction_min": 0.3333}}
    return cam_nc.grip_report(checks, tmp_path, plan, shop, ["P1"])


def test_the_grip_report_names_each_setup_s_parallels_and_what_the_rule_picks(tmp_path):
    assert cam_nc.vise_grip_rule()["stickout_after_cut_min_mm"] == pytest.approx(3.175)
    report = _grip_setup(tmp_path, 1.5)
    (row,) = report["setups"]
    assert (row["setup"], row["programs"], row["status"]) == (2, ["P1"], "more grip available")
    assert row["stickout_mm"] / _IN == pytest.approx(0.4605, abs=5e-5)
    assert row["suggested_mm"] == pytest.approx(1.25 * _IN)
    assert row["grip_needed_mm"] == pytest.approx(6.35, abs=0.01)
    (finding,) = cam_nc.grip_findings(report)
    assert (finding.program, finding.check) == ("setup 2 (P1)", "grip")
    assert "the rule picks 1.2500 in (air 0.21" in finding.detail
    # On the rule's pick it passes; one height shorter is too low.
    assert [r["status"] for r in _grip_setup(tmp_path, 1.25)["setups"]] == ["ok"]
    assert cam_nc.grip_findings(_grip_setup(tmp_path, 1.25)) == []
    low = _grip_setup(tmp_path, 1.125)
    assert [r["status"] for r in low["setups"]] == ["too low"]
    assert "the rule picks 1.2500 in" in cam_nc.grip_lines(low)[0]


def test_a_waived_setup_passes_and_an_unwaived_or_stale_waiver_fails(tmp_path):
    breaking = _grip_setup(tmp_path, 1.5)
    reason = "no owned parallel gives both the air and the grip (plan Grip note)"
    # The waived setup is reported, with its reason, and does not fail.
    assert cam_nc.grip_findings(breaking, {"skim": reason}) == []
    assert cam_nc.grip_lines(breaking, {"skim": reason})[0].endswith(f"(waived: {reason})")
    # A waiver for another setup leaves this one failing, and is stale itself.
    found = cam_nc.grip_findings(breaking, {"saw": reason})
    assert [f.program for f in found] == ["setup 2 (P1)", "setup saw"]
    assert "remove the waiver" in found[1].detail
    # Once the setup keeps the rule its waiver fails.
    (stale,) = cam_nc.grip_findings(_grip_setup(tmp_path, 1.25), {"skim": reason})
    assert (stale.program, stale.check) == ("setup skim", "grip") and "keeps rule T-grip" in stale.detail
    # A waiver with no reason waives nothing and is itself refused.
    found = cam_nc.grip_findings(breaking, {"skim": " "})
    assert [f.program for f in found] == ["setup skim", "setup 2 (P1)"] and "argued reason" in found[0].detail


def test_a_setup_whose_milling_stays_off_the_jaws_is_not_held_to_t_grip(tmp_path):
    (tmp_path / "P1.nc").write_text(_inches("G0 X0 Y-10 Z25\nG1 Z2 F300\nG1 X5\nG0 Z25\n"), encoding="utf-8")
    checks = [("P1", "keep_out", {"radius": 3.175, "boxes": _jaws_at(10.0)})]
    plan = {"setups": [{"title": "Pocket", "programs": ["P1"], "vise_hold": {"parallel_height_mm": 25.4}}]}
    shop = {"workholding": {"vise-pm-6": {"jaw_height_mm": _VISE_JAW_H}}, "limits": {}}
    report = cam_nc.grip_report(checks, tmp_path, plan, shop, ["P1"])
    assert [r["status"] for r in report["setups"]] == ["no cut at the jaws"]
    assert cam_nc.grip_findings(report) == []


def test_cnc_toml_tools_cutting_and_the_machine_alone_of_the_inventory_are_cam_inputs():
    """The floor's file, the end mills' corners and the machine definition key
    every posted set; the inventory's other files do not, so an unrelated
    record edit leaves every set fresh."""
    import _cam_programs
    import _shop_equipment

    inputs = _cam_programs.cam_inputs("ms_stop_block")
    assert [k for k in inputs if k.startswith("shop-equipment/")] == [
        "shop-equipment/cnc.toml", "shop-equipment/tools-cutting.toml", "shop-equipment/pm-30mv.fcm"]
    assert inputs["shop-equipment/cnc.toml"] == _shop_equipment.DIRECTORY / "cnc.toml"
    assert "jaw-clearance" in _shop_equipment.merge([inputs["shop-equipment/cnc.toml"]])["cnc"]
    assert "corner_chamfer_in" in _shop_equipment.merge([inputs["shop-equipment/tools-cutting.toml"]])["tools"]["endmill-ferrous-1-2-var-4fl"]


def test_a_recipes_declared_extra_inputs_key_its_posted_set():
    """The stick's numeral DXFs, which its recipe reads and the CAM contract
    does not carry, are inputs under ``extra/<path>``; a recipe declaring
    none adds none."""
    names = ("ms-stick-numerals-1.dxf", "ms-stick-numerals-2.dxf", "ms-stick-numerals-3.dxf")
    inputs = _cam_programs.cam_inputs("ms_stick")
    assert {k: v for k, v in inputs.items() if k.startswith("extra/")} == {
        f"extra/cad/references/{name}": _cam_programs.REPO_ROOT / "cad" / "references" / name for name in names}
    assert not any(k.startswith("extra/") for k in _cam_programs.cam_inputs("ms_stop_block"))
    # A bare annotation ahead of the assignment does not hide the declaration.
    annotated = 'EXTRA_INPUTS: tuple[str, ...]\nEXTRA_INPUTS = ("cad/references/a.dxf",)\n'
    assert _cam_programs._extra_inputs_from_source(annotated) == ("cad/references/a.dxf",)


def test_only_the_recipes_importing_the_flat_bar_helpers_key_them():
    """``_cam_flatbar`` is a recipe-side module: the four flat-bar recipes that
    import it take it as an input, and a recipe that does not stays unkeyed by it."""
    for stem in ("ch_amplitude_bar", "ch_channel_lever", "ch_connecting_rod", "ch_rocker_strap"):
        assert _cam_programs.cam_inputs(stem)["flatbar"] == _cam_programs.SCRIPTS_DIR / "_cam_flatbar.py"
    assert "flatbar" not in _cam_programs.cam_inputs("ms_stop_block")


@pytest.mark.parametrize(("declaration", "error"), [
    ('EXTRA_INPUTS = ("cad/references/no-such-file.dxf",)', "declares missing EXTRA_INPUTS"),
    ("EXTRA_INPUTS = tuple(sorted(NAMES))", "malformed node"),
    ('EXTRA_INPUTS = ("cad/../../outside.dxf",)', "repository-relative"),
    ('EXTRA_INPUTS = ("C:/outside.dxf",)', "repository-relative"),
    ('EXTRA_INPUTS = "cad/references/ms-stick-numerals-1.dxf"', "tuple of repository-relative"),
])
def test_a_broken_extra_inputs_declaration_fails_its_own_recipe_not_task_loading(tmp_path, declaration, error):
    for stem, extra in (("good_part", 'EXTRA_INPUTS = ("cad/references/ms-stick-numerals-1.dxf",)'), ("bad_part", declaration)):
        (tmp_path / stem).mkdir()
        (tmp_path / stem / "cam.py").write_text(f'PROGRAMS = (("x-01-face", ("face",)),)\n{extra}\n', encoding="utf-8")
    errors = _cam_programs.cam_errors(tmp_path, enrolled=("good_part", "bad_part"))
    assert list(errors) == ["bad_part"] and error in errors["bad_part"]
    assert _cam_programs.extra_input_paths("good_part", tmp_path) == {
        "extra/cad/references/ms-stick-numerals-1.dxf": _cam_programs.REPO_ROOT / "cad/references/ms-stick-numerals-1.dxf"}


# ch-channel-lever-01-face-b leaves KNOWN_JAW_CLEARANCE_VIOLATIONS with #3647, which makes it
# clear the jaws; until then it is listed without a stop. The exemption counts
# only while the file is listed, so the test passes on main, here, and after
# either PR merges first, with no edit.
_STOP_PENDING = {"ch-channel-lever-01-face-b.nc": "#3647"}


def test_a_listed_jaw_clearance_violation_is_stopped_in_the_op_that_runs_it():
    """Every file on KNOWN_JAW_CLEARANCE_VIOLATIONS opens each op that runs it
    (its instruction says "Run <program>") with cam_nc.DO_NOT_RUN_STOP, citing
    the shop floor; no op carries that stop for a file off the list."""
    # The traveler prints the floor in inches, as dot-leading three places.
    floor = f"{cam_nc.jaw_clearance_min_mm() / _gcode.MM_PER_INCH:.3f}".removeprefix("0") + " floor"
    listed = cam_nc.KNOWN_JAW_CLEARANCE_VIOLATIONS
    stopped: dict[str, int] = {}
    wrong = []
    for stem in _cam_programs.CAM_STEMS:
        plan = tomllib.loads(_cam_programs.cam_inputs(stem)["plan"].read_text(encoding="utf-8"))
        names = _cam_programs.program_names(stem)
        for setup in plan["setups"]:
            for op in setup["operations"]:
                texts = [op[key] for key in ("instruction", "instruction_detailed") if key in op]
                runs = [f"{n}.nc" for n in names if re.search(rf"\bRun {re.escape(n)}\b", op.get("instruction", ""))]
                stops = [t.startswith(cam_nc.DO_NOT_RUN_STOP) for t in texts]
                for file in runs:
                    if file in listed and file not in _STOP_PENDING:
                        if not all(stops) or not all(floor in t for t in texts):
                            wrong.append(f"{stem}: an op running listed {file} does not open with the stop citing the {floor}")
                        stopped[file] = stopped.get(file, 0) + 1
                if any(stops) and (not runs or any(file not in listed for file in runs)):
                    wrong.append(f"{stem}: an op running {runs or 'no program'} carries the stop, off the list")
    assert wrong == []
    assert sorted(stopped) == sorted(listed.keys() - _STOP_PENDING.keys())


def test_the_floor_is_read_from_cnc_toml_alone(tmp_path, monkeypatch):
    """No other inventory file reaches cam_nc: a broken or duplicating file
    beside cnc.toml leaves the floor (and verify) as cnc.toml says (#3635)."""
    import _cam_programs
    import _shop_equipment

    directory = tmp_path / "shop-equipment"
    directory.mkdir()
    cnc = directory / "cnc.toml"
    cnc.write_text("[cnc.jaw-clearance]\njaw_clearance_min_mm = 1.5\n", encoding="utf-8")
    # Malformed, and a duplicate of cnc.toml's record: either breaks a load()
    # of the whole directory.
    (directory / "other.toml").write_text(
        "[cnc.jaw-clearance]\njaw_clearance_min_mm = 0.1\n[stock\n", encoding="utf-8"
    )
    # A whole-directory load() would now read this directory (its default
    # argument binds the real one at import, so patch the function).
    real_load = _shop_equipment.load
    monkeypatch.setattr(_shop_equipment, "load", lambda directory=directory: real_load(directory))
    with pytest.raises(ValueError):
        _shop_equipment.load()
    monkeypatch.setattr(_cam_programs, "CNC_EQUIPMENT_PATH", cnc)
    assert cam_nc.jaw_clearance_min_mm() == 1.5
    # verify reads the floor before any check, so it too must not touch other.toml.
    assert cam_nc.verify([], tmp_path) == []


def test_a_reamer_rapided_out_of_its_bore_is_caught(tmp_path):
    fed = _program(tmp_path, "G0 X10 Y5 Z5\nG0 Z1\nG1 Z-7 F80\nG1 Z1 F80\nG0 Z5\n")
    assert _gcode.check_feed_out(fed, 0.0) == []
    rapided = _program(tmp_path, "G0 X10 Y5 Z5\nG0 Z1\nG1 Z-7 F80\nG0 Z5\n")
    assert [f.detail for f in _gcode.check_feed_out(rapided, 0.0)] == [
        "G0 from X10.000 Y5.000 Z-7.000, below the stock top 0.000"
    ]


def test_freecad_older_than_26_3_is_refused(tmp_path, monkeypatch):
    exe = tmp_path / "freecadcmd.exe"
    exe.write_text("", encoding="utf-8")
    monkeypatch.setenv(cam_nc.FREECAD_ENV, str(exe))
    monkeypatch.setattr(cam_nc, "freecad_version", lambda _path: (1, 1))
    with pytest.raises(cam_nc.FreeCadError, match="needs 26.3"):
        cam_nc.resolve_freecadcmd()
    monkeypatch.setattr(cam_nc, "freecad_version", lambda _path: (26, 3))
    assert cam_nc.resolve_freecadcmd() == exe



def test_engagement_sees_what_a_finish_pass_really_meets(tmp_path):
    stock = ((0.0, 20.0), (0.0, 10.0), (0.0, 5.0))
    # A wall at Y5 (the part beyond it): one rough pass leaves 0.5 on it, the
    # finish pass along -X has the wall on its right (climb under M3).
    rough = "M3 S2000\nG0 X-5 Y1.5 Z5\nG1 Z2 F100\nG1 X25\nG0 Z8\n"
    finish = "G0 X25 Y2 Z8\nG0 Z5\nG1 Z2 F100\nG1 X-5\nG0 Z8\n"
    kwargs = {
        "stock": stock, "radius": 3.0, "max_radial": 0.5, "z": 2.0,
        "window": ((-10.0, 30.0), (2.0, 2.0)), "min_length": 25.0, "cut": "climb",
    }
    good = _program(tmp_path, rough + finish)
    assert _gcode.check_engagement(good, **kwargs) == []
    last = _gcode.engagements(good, stock, 3.0)[-1]
    assert last.radial == pytest.approx(0.5, abs=0.06) and last.axial == pytest.approx(3.0) and last.side == "climb"
    # The rough pass stopped short of the far end: the finish meets the full 5 there.
    short = _program(tmp_path, rough.replace("X25", "X12") + finish)
    assert any("radial > 0.500" in f.detail for f in _gcode.check_engagement(short, **kwargs))
    # The finish run +X: the wall on its left, conventional.
    backward = _program(tmp_path, rough + finish.replace("X25", "XA").replace("X-5", "X25").replace("XA", "X-5"))
    assert [f.detail for f in _gcode.check_engagement(backward, **kwargs)] == [
        "X-5.000 Y2.000 -> X25.000 Y2.000 Z2.000 cuts conventional under M3, declared climb"
    ]
    # Nothing selected is a finding, not a pass.
    assert _gcode.check_engagement(good, **{**kwargs, "z": 1.0})[0].check == "engagement"


def test_a_declared_engagement_cut_reads_the_spindle_and_refuses_slots(tmp_path):
    stock = ((0.0, 20.0), (0.0, 10.0), (0.0, 5.0))
    rough = "G0 X-5 Y1.5 Z5\nG1 Z2 F100\nG1 X25\nG0 Z8\n"
    finish = "G0 X25 Y2 Z8\nG0 Z5\nG1 Z2 F100\nG1 X-5\nG0 Z8\n"
    kwargs = {"stock": stock, "radius": 3.0, "max_radial": 10.0, "z": 2.0,
              "window": ((-10.0, 30.0), (2.0, 2.0)), "min_length": 25.0}
    # The same -X finish under M4: the wall on its right is conventional.
    reversed_spindle = _program(tmp_path, "M4 S2000\n" + rough + finish)
    assert _gcode.check_engagement(reversed_spindle, **kwargs, cut="conventional") == []
    assert [f.detail for f in _gcode.check_engagement(reversed_spindle, **kwargs, cut="climb")] == [
        "X25.000 Y2.000 -> X-5.000 Y2.000 Z2.000 cuts conventional under M4, declared climb"
    ]
    stopped = _program(tmp_path, rough + finish)
    assert [f.detail for f in _gcode.check_engagement(stopped, **kwargs, cut="climb")] == [
        "X25.000 Y2.000 -> X-5.000 Y2.000 Z2.000: spindle stopped (no M3/M4 in force), declared climb"
    ]
    # A slot through solid stock meets it on both sides: no declared way holds.
    slot = _program(tmp_path, "M3 S2000\nG0 X-5 Y5 Z5\nG1 Z2 F100\nG1 X25\nG0 Z8\n")
    slot_kwargs = {**kwargs, "window": ((-10.0, 30.0), (5.0, 5.0))}
    assert [f.detail for f in _gcode.check_engagement(slot, **slot_kwargs, cut="conventional")] == [
        "X-5.000 Y5.000 -> X25.000 Y5.000 Z2.000 meets stock on both sides, declared conventional"
    ]
    with pytest.raises(ValueError, match="cut 'up'"):
        _gcode.check_engagement(slot, **slot_kwargs, cut="up")


def test_engagement_follows_an_arc_and_a_slot(tmp_path):
    stock = ((-20.0, 20.0), (-20.0, 20.0), (0.0, 5.0))
    # G2 rings round the origin: R11 cuts 10..12, then R10.5 meets 9.5..10,
    # inside its circle: on the right of clockwise travel, climb.
    rings = (
        "G0 X11 Y0 Z5\nG1 Z2 F100\nG2 X11 Y0 I-11 J0\nG0 Z8\n"
        "G0 X10.5 Y0\nG0 Z5\nG1 Z2 F100\nG2 X10.5 Y0 I-10.5 J0\nG0 Z8\n"
    )
    first, second = [e for e in _gcode.engagements(_program(tmp_path, rings), stock, 1.0) if e.move.centre]
    assert first.side == "both" and first.radial == pytest.approx(2.0, abs=0.06)
    assert second.side == "climb" and second.radial == pytest.approx(0.5, abs=0.06)


def test_a_plunge_is_a_straight_drop_and_a_helix_is_not_one(tmp_path):
    stock = ((-20.0, 20.0), (-20.0, 20.0), (0.0, 5.0))
    kwargs = {"stock": stock, "radius": 1.0, "max_radial": None, "plunge_feed": 100.0}
    # A full turn of helix ending over its start, 2 down, at the side feed:
    # a ramp, which the plunge feed does not govern.
    helix = _program(tmp_path, "M3 S2000\nG0 X5 Y0 Z6\nG1 Z5 F100\nG2 X5 Y0 Z3 I-5 J0 F300\nG0 Z8\n")
    assert _gcode.check_engagement(helix, **kwargs) == []
    # A straight drop into the stock at that feed is a plunge over its feed.
    drop = "M3 S2000\nG0 X5 Y0 Z6\nG1 Z5 F100\nG1 Z3 F{}\nG0 Z8\n"
    assert [f.detail for f in _gcode.check_engagement(_program(tmp_path, drop.format(300)), **kwargs)] == [
        "X5.000 Y0.000 -> X5.000 Y0.000 Z3.000: plunges 2.000 into stock at F300.0, over the plunge feed 100.0"
    ]
    assert _gcode.check_engagement(_program(tmp_path, drop.format(100)), **kwargs) == []


def test_engagement_lets_a_level_open_wider_and_refuses_plunges_into_stock(tmp_path):
    stock = ((0.0, 40.0), (0.0, 40.0), (0.0, 5.0))
    # Rows along X at Z2: Y1 opens the level (4 of stock), Y4 steps 3, Y10
    # steps 6; the steps between them run in the air off the stock's ends.
    rows = "M3 S2000\nG0 X-5 Y1 Z8\nG1 Z2 F100\nG1 X45 F300\nG1 Y4\nG1 X-5\nG1 Y10\nG1 X45\nG0 Z8\n"
    kwargs = {"stock": stock, "radius": 3.0, "max_radial": 3.5, "cell": 0.1, "rate": 6.0, "min_length": 20.0}

    def flagged(text, **more):
        return sorted({f.detail.split(" Y")[1].split(" ")[0] for f in _gcode.check_engagement(_program(tmp_path, text), **kwargs, **more)})

    assert flagged(rows) == ["1.000", "10.000"]
    assert flagged(rows, opening_radial=6.0) == ["10.000"]
    # A drop 3 into the stock beside the rows: a plunge; the level's first
    # descent, off the stock's end, is not.
    drop = rows + "G0 X20 Y30\nG0 Z8\nG1 Z2 F100\nG0 Z8\n"
    found = _gcode.check_engagement(_program(tmp_path, drop), **{**kwargs, "min_length": 0.0}, opening_radial=6.0, max_plunge=0.0)
    assert [f.detail for f in found if "plunges" in f.detail] == [
        "X20.000 Y30.000 -> X20.000 Y30.000 Z2.000: plunges 3.000 into stock, over 0.000 (ramp, helix or enter from the air)"
    ]


def test_max_plunge_uses_coordinate_tolerance_not_cell_size(tmp_path):
    # #4228: with cell=0.25 and max_plunge=0.0, a straight plunge 0.10 deep
    # (between _TOL_MM and cell) must be rejected, not masked by XY cell slack.
    stock = ((0.0, 20.0), (0.0, 20.0), (0.0, 5.0))
    kwargs = {"stock": stock, "radius": 3.0, "max_radial": None, "cell": 0.25}
    shallow = _program(tmp_path, "M3 S2000\nG0 X10 Y10 Z8\nG1 Z4.9 F100\nG0 Z8\n")
    found = _gcode.check_engagement(shallow, **kwargs, max_plunge=0.0)
    assert [f.detail for f in found] == [
        "X10.000 Y10.000 -> X10.000 Y10.000 Z4.900: plunges 0.100 into stock, over 0.000 (ramp, helix or enter from the air)"
    ]
    # Stopping at the stock top or plunging in air beside the stock passes.
    air = _program(tmp_path, "M3 S2000\nG0 X-5 Y10 Z8\nG1 Z2 F100\nG0 Z8\n")
    assert _gcode.check_engagement(air, **kwargs, max_plunge=0.0) == []
    touch = _program(tmp_path, "M3 S2000\nG0 X10 Y10 Z8\nG1 Z5.0 F100\nG0 Z8\n")
    assert _gcode.check_engagement(touch, **kwargs, max_plunge=0.0) == []
    # Non-zero max_plunge allows up to _TOL_MM rounding and rejects 0.05 over.
    within = _program(tmp_path, "M3 S2000\nG0 X10 Y10 Z8\nG1 Z3.998 F100\nG0 Z8\n")
    assert _gcode.check_engagement(within, **kwargs, max_plunge=1.0) == []
    over = _program(tmp_path, "M3 S2000\nG0 X10 Y10 Z8\nG1 Z3.95 F100\nG0 Z8\n")
    assert [f.detail for f in _gcode.check_engagement(over, **kwargs, max_plunge=1.0)] == [
        "X10.000 Y10.000 -> X10.000 Y10.000 Z3.950: plunges 1.050 into stock, over 1.000 (ramp, helix or enter from the air)"
    ]


@pytest.mark.parametrize("angle_deg", [0, 15, 45])
@pytest.mark.parametrize("cell", [0.05, 0.03, 0.0254, 0.025, 0.0245, 0.023, 0.021, 0.02])
def test_straight_full_width_slot_stays_within_diameter_plus_cell(tmp_path, angle_deg, cell):
    # #3780: a 1/4 in (6.350 mm) cutter cutting a straight full-width slot must
    # stay within D + cell across cell sizes without per-bin quantization jumps.
    stock = ((0.0, 50.0), (0.0, 40.0), (0.0, 5.0))
    rad = math.radians(angle_deg)
    x0, y0 = 10.0, 10.0
    x1, y1 = x0 + 20.123 * math.cos(rad), y0 + 20.123 * math.sin(rad)
    text = f"M3 S2000\nG0 X{x0:.4f} Y{y0:.4f} Z8\nG1 Z2 F100\nG1 X{x1:.4f} Y{y1:.4f} F300\nG0 Z8\n"
    program = _program(tmp_path, text)
    assert _gcode.check_engagement(program, stock, 3.175, max_radial=6.35, z=2.0, cell=cell) == []
    # A tighter limit still catches the full-width slot.
    if cell == 0.025:
        found = _gcode.check_engagement(program, stock, 3.175, max_radial=6.10, z=2.0, cell=cell)
        assert len(found) == 1 and "radial > 6.100" in found[0].detail


def test_a_shank_beside_a_wall_the_flutes_finished_must_stand_off_it(tmp_path):
    # The part is Y > 10, 10 deep, the stock 5 wider, with 6 of flute: the
    # first level finishes the wall to Z-5, the second to Z-10 with its shank
    # beside the first's wall from Z-4 up. A shank .02 wider than the cutter
    # rubs that wall when the second level runs on the first's line; .1
    # further off, it clears.
    stock = ((0.0, 10.0), (5.0, 14.0), (-10.0, 0.0))
    levels = "M3 S2000\nG0 X-5 Y7 Z1\nG1 Z-5 F100\nG1 X15\nG0 Z1\nG0 X-5 Y{y}\nG1 Z-10\nG1 X15\nG0 Z1\n"
    kwargs = {"stock": stock, "radius": 3.0, "shank_radius": 3.02, "flute_length": 6.0, "min_clear": 0.02, "cell": 0.01}
    rubbing = _gcode.check_shank(_program(tmp_path, levels.format(y=7)), **kwargs)
    assert [f.check for f in rubbing] == ["shank"] and "X-5.000 Y7.000 -> X15.000 Y7.000 Z-10.000" in rubbing[0].detail
    assert _gcode.check_shank(_program(tmp_path, levels.format(y=6.9)), **kwargs) == []
    # The same stand-off with a shank .1 wider than the cutter rubs again.
    wider = _gcode.check_shank(_program(tmp_path, levels.format(y=6.9)), **{**kwargs, "shank_radius": 3.1})
    assert [f.check for f in wider] == ["shank"]
    # The shank looks as far as the floor asks: on a line 4.5 off the wall
    # its surface is 1.48 off, which a 1.6 floor fails and a 1.4 floor passes.
    far = _program(tmp_path, levels.format(y=5.5))
    assert [f.check for f in _gcode.check_shank(far, **{**kwargs, "min_clear": 1.6})] == ["shank"]
    assert _gcode.check_shank(far, **{**kwargs, "min_clear": 1.4}) == []
    # A box no feed move cuts proves nothing.
    away = ((50.0, 60.0), (0.0, 14.0), (-10.0, 0.0))
    missed = _gcode.check_shank(_program(tmp_path, levels.format(y=6.9)), **{**kwargs, "stock": away})
    assert [f.detail for f in missed] == [f"no feed move cuts the stock {away}"]


def test_a_bundle_not_built_from_this_checkout_exits_2_before_freecad(tmp_path, monkeypatch):
    stem = "sm_knife_mount"
    stale_input = tmp_path / "input.toml"
    stale_input.write_text("", encoding="utf-8")
    monkeypatch.setattr(
        cam_nc._cam_programs, "cam_inputs", lambda _stem, _out: {"recipe": stale_input, "plan": stale_input}
    )
    monkeypatch.setattr(
        cam_nc._features_provenance, "features_current",
        lambda part, _out: [f"geometry input changed since the bundle was built: cad/scripts/build_{part}.py"],
    )

    def freecad(*_args, **_kwargs):
        raise AssertionError("FreeCAD ran on a stale bundle")

    monkeypatch.setattr(cam_nc, "run_freecad", freecad)
    previous = _cam_programs.cam_outputs(stem, tmp_path)
    previous[0].parent.mkdir(parents=True)
    for path in previous:
        path.write_text("previous success", encoding="utf-8")
    assert cam_nc.main([stem, "--out", str(tmp_path)]) == 2
    assert not any(path.exists() for path in previous)


def test_travel_holds_each_file_and_each_clamping_to_the_mill(tmp_path):
    """Each file alone fits the 180 Y travel; the two run in one placement
    (or one with the probe touches its plan prints) do not, unless the second
    is posted in a work offset that brings it back; a placement printed too
    near the table's front edge leaves the span the spindle reaches."""
    travel = {"x": 531.0, "y": 180.0, "z": 356.0}
    (tmp_path / "a.nc").write_text("G0 X0 Y-100 Z5\nG1 Z-1 F100\nG1 Y-10\nG0 Z5\n", encoding="utf-8")
    (tmp_path / "b.nc").write_text("G0 X0 Y0 Z5\nG1 Z-1 F100\nG1 Y85\nG0 Z5\n", encoding="utf-8")
    assert cam_nc.travel_findings(tmp_path, [], travel) == []
    both = cam_nc.travel_findings(tmp_path, [{"name": "A", "programs": ["a", "b"]}], travel)
    assert [(f.program, f.check) for f in both] == [("clamping A", "travel")]
    assert "Y -100.000..85.000 spans 185.000" in both[0].detail
    touch = cam_nc.travel_findings(tmp_path, [{"name": "A", "programs": ["a"], "reach": {"y": [85.0]}}], travel)
    assert [f.program for f in touch] == ["clamping A"]
    offset = {"name": "A", "programs": ["a", "b"], "offsets": {"b": (0.0, -50.0, 0.0)}}
    assert cam_nc.travel_findings(tmp_path, [offset], travel) == []
    mill = cam_nc.table_y_reach_mm()
    front, back, margin = mill["front"], mill["back"], mill["margin"]
    placed = {"name": "A", "programs": ["a"], "table_y0_mm": front + margin + 100.0}
    assert cam_nc.travel_findings(tmp_path, [placed], travel) == []
    (early,) = cam_nc.travel_findings(tmp_path, [{**placed, "table_y0_mm": front + margin + 99.0}], travel)
    assert "leaves the spindle's" in early.detail
    (late,) = cam_nc.travel_findings(tmp_path, [{**placed, "table_y0_mm": back - margin + 11.0}], travel)
    assert "leaves the spindle's" in late.detail
    # Whatever stands on the table behind the work keeps the floor short of
    # the column's bracket at the clamping's front-most Y (a's -100).
    clear = -100.0 + mill["column"] - mill["floor"]
    assert cam_nc.travel_findings(tmp_path, [{**placed, "rear_mm": clear}], travel) == []
    (column,) = cam_nc.travel_findings(tmp_path, [{**placed, "rear_mm": clear + 1.0}], travel)
    assert (column.check, column.program) == ("column", "clamping A")
    (missing,) = cam_nc.travel_findings(tmp_path, [{"name": "A", "programs": ["c"], "reach": {"y": [0.0]}}], travel)
    assert "names c, which is not posted" in missing.detail
    # A full circle starts and ends at Y0: its sides, not its ends, set the span.
    (tmp_path / "c.nc").write_text("G0 X95 Y0 Z5\nG1 Z-1 F100\nG3 X95 Y0 I-95 J0\nG0 Z5\n", encoding="utf-8")
    (alone,) = cam_nc.travel_findings(tmp_path, [], travel)
    assert alone.program == "c.nc" and alone.detail.startswith("Y -95.000..95.000 spans 190.000")
    # A hand-tap stop retracts in machine coordinates, then moves X and Y
    # in part ones with Z unknown: those moves still count in its clamping.
    (tmp_path / "c.nc").unlink()
    (tmp_path / "tap.nc").write_text("G53 G0 Z0\nG0 X0 Y90\nM30\n", encoding="utf-8")
    assert cam_nc.travel_findings(tmp_path, [], travel) == []
    (tap,) = cam_nc.travel_findings(tmp_path, [{"name": "T", "programs": ["a", "tap"]}], travel)
    assert "Y -100.000..90.000 spans 190.000" in tap.detail


def test_handoff_findings_catches_m6_rpm_and_m0_drift_against_posted_nc(tmp_path):
    plan = tmp_path / "plan.toml"
    plan.write_text(
        '[[setups]]\n'
        '[[setups.operations]]\n'
        'instruction = "Run foo-01-face (`M6 T1`; set 2800). At its `M0`: flip."\n'
        '[[setups.operations]]\n'
        'instruction = "Same file, `M6 T2`; set 1200."\n',
        encoding="utf-8",
    )
    nc = tmp_path / "foo-01-face.nc"
    # Clean match: T1 @ 2800, M0 pause, T2 @ 1200.
    nc.write_text(
        "G20\n%wait\nM6 T1\nM3 S2800\nG0 X1 Y1 Z0.2\nM5\n%wait\nM0\n%wait\nM6 T2\nM3 S1200\nM5\nM2\n",
        encoding="utf-8",
    )
    assert cam_nc.handoff_findings(plan, tmp_path) == []

    # Drift: T3 instead of T2, S900 instead of S1200, and no M0 pause.
    nc.write_text(
        "G20\n%wait\nM6 T1\nM3 S2800\nG0 X1 Y1 Z0.2\nM5\n%wait\nM6 T3\nM3 S900\nM5\nM2\n",
        encoding="utf-8",
    )
    details = [f.detail for f in cam_nc.handoff_findings(plan, tmp_path)]
    assert details == [
        "plan mentions an M0 stop, but the posted file has 0 M0 pauses",
        "plan cites M6 T2, posted file has M6 tools [1, 3]",
        "plan says 'set 1200', posted file has S words [900, 2800]",
    ]

    # Reverse drift: posted M0 pause with no stop described in plan.
    plan.write_text(
        '[[setups]]\n[[setups.operations]]\ninstruction = "Run foo-01-face (`M6 T1`; set 2800)."\n',
        encoding="utf-8",
    )
    nc.write_text(
        "G20\n%wait\nM6 T1\nM3 S2800\nG0 X1 Y1 Z0.2\nM5\n%wait\nM0\nM2\n",
        encoding="utf-8",
    )
    assert [f.detail for f in cam_nc.handoff_findings(plan, tmp_path)] == [
        "posted file has 1 M0 pause(s), but the plan ops running it describe no stop"
    ]

    # Lowercase 'run', rework 'Only if' prose (still checks M6!), adjacent optional M6,
    # console M6 reload on a no-M6 program, intervening non-program op before 'Same file',
    # and drifted 'set <RPM>' on a spindle-off tap/probe file (#4450 Codjiflo r1/r2).
    plan.write_text(
        '[[setups]]\n'
        '[[setups.operations]]\n'
        'instruction = "Only if shallow: run foo-01-face (`M6 T9` and `M6 T8` (if reloaded); set 1200)."\n'
        '[[setups.operations]]\n'
        'instruction = "Inspect part on plate."\n'
        '[[setups.operations]]\n'
        'instruction = "Same file, `M6 T7`."\n'
        '[[setups.operations]]\n'
        'instruction = "Lock; run foo-02-tap (set 900); before re-running, console `M6 T2`."\n',
        encoding="utf-8",
    )
    nc.write_text("G20\nM6 T1\nM3 S2800\nM5\nM2\n", encoding="utf-8")
    (tmp_path / "foo-02-tap.nc").write_text("G20\nG53 G0 Z0\nM30\n", encoding="utf-8")
    r1_details = [(f.program, f.detail) for f in cam_nc.handoff_findings(plan, tmp_path)]
    assert r1_details == [
        ("foo-01-face.nc", "plan cites M6 T9, posted file has M6 tools [1]"),
        ("foo-01-face.nc", "plan says 'set 1200', posted file has S words [2800]"),
        ("foo-01-face.nc", "plan cites M6 T7, posted file has M6 tools [1]"),
        ("foo-02-tap.nc", "plan says 'set 900', posted file has S words []"),
    ]


def test_fixtures_side_clearance_keeps_vertical_floor_and_catches_overlap(tmp_path):
    """Per-solid ``side_clearance`` relaxes only horizontal air beside a solid
    while keeping the full vertical ``clearance`` floor above it and zero-overlap
    everywhere."""
    solid = {**_CLAMP, "side_clearance": 0.4}
    slim = {**_TOOL, "holder_radius": 3.175}
    # Overlap still fails (_CLAMP spans Z 10..30).
    assert [
        f.check
        for f in _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X25 Y0\nG1 Z15 F100\nG1 Z50\n"), [slim], [solid], clearance=1.0
        )
    ] == ["fixture"]
    # 0.5 mm vertically above _CLAMP (Z30.5) still fails the 1.0 mm vertical floor.
    assert [
        f.check
        for f in _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X25 Y0\nG1 Z30.5 F100\nG1 Z50\n"), [slim], [solid], clearance=1.0
        )
    ] == ["fixture_clearance"]
    # Vertical plunge 0.5 mm horizontally beside _CLAMP (20 - 3.175 - 0.5 = 16.325) passes >= 0.4 mm.
    assert (
        _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X16.325 Y0\nG1 Z15 F100\nG1 Z50\n"),
            [slim],
            [solid],
            clearance=1.0,
        )
        == []
    )
    # 0.3 mm horizontally beside _CLAMP (16.525) fails the 0.4 mm side floor.
    assert [
        f.check
        for f in _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X16.525 Y0\nG1 Z15 F100\nG1 Z50\n"),
            [slim],
            [solid],
            clearance=1.0,
        )
    ] == ["fixture_clearance"]
    # Passing close above the top corner (across=0.05 -> X16.775, along=0.2 -> Z30.2) still fails.
    assert [
        f.check
        for f in _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X16.775 Y0\nG1 Z30.2 F100\nG1 Z50\n"),
            [slim],
            [solid],
            clearance=1.0,
        )
    ] == ["fixture_clearance"]


def test_tool_section_reindexes_stops_for_per_section_fixtures(tmp_path):
    """Slicing a multi-tool program via ``tool_section(k)`` re-indexes stop
    ``moves_before`` so ``check_fixtures`` sees a single tool section."""
    program = _program(
        tmp_path,
        "M6 T1\nG0 Z50\nG0 X0 Y0\nG1 Z-1 F100\nG0 Z50\n"
        "M6 T2\nG0 Z50\nG0 X0 Y0\nG1 Z-2 F100\nG0 Z50\n",
    )
    sec1 = program.tool_section(1)
    assert len(sec1.tool_sections()) == 1
    assert _gcode.check_fixtures(sec1, [_TOOL], [_CLAMP], clearance=1.0) == []


def test_cam_fixtures_constants_match_shop_equipment():
    """Shared spindle/holder constants in ``_cam_fixtures`` stay pinned to
    ``cad/config/shop-equipment/``."""
    import _cam_fixtures
    import _shop_equipment

    inv = _shop_equipment.load()
    pm = inv["machines"]["pm-30mv"]
    weldon = inv["holders"]["end-mill-holder-r8-1-2"]
    er16 = inv["holders"]["er16-collet-chuck-r8"]
    assert math.isclose(_cam_fixtures.SPINDLE_NOSE_RADIUS_MM, pm["spindle_nose_od_in"] * 25.4 / 2, abs_tol=1e-6)
    assert math.isclose(_cam_fixtures.QUILL_COLLAR_RADIUS_MM, pm["quill_collar_od_in"] * 25.4 / 2, abs_tol=1e-6)
    assert math.isclose(
        _cam_fixtures.QUILL_COLLAR_OVER_NOSE_MM, pm["quill_collar_underside_over_nose_in"] * 25.4, abs_tol=1e-6
    )
    assert math.isclose(_cam_fixtures.WELDON_GAUGE_MM, weldon["gauge_len_in"] * 25.4, abs_tol=1e-6)
    assert math.isclose(_cam_fixtures.WELDON_NOSE_RADIUS_MM, weldon["nose_od_in"] * 25.4 / 2, abs_tol=1e-6)
    assert math.isclose(_cam_fixtures.ER16_GAUGE_MM, er16["projection_in"] * 25.4, abs_tol=1e-6)


def test_cam_fixtures_builders():
    """Core solid and tool-stack builders in ``_cam_fixtures`` produce valid
    shapes for ``_gcode.check_fixtures`` and ``_gcode.check_supports``."""
    import _cam_fixtures
    import _process_plans

    shop = _process_plans.load_shop()
    vise_rec = shop["workholding"]["vise-pm-6"]
    solids = _cam_fixtures.vise_solids(vise_rec, across=50.0, parallel_height=25.4)
    assert [s["name"] for s in solids] == [
        "the fixed jaw",
        "the moving jaw",
        "the vise bed",
        "the fixed-jaw parallel",
        "the moving-jaw parallel",
    ]
    clamp = _cam_fixtures.step_clamp(0, 25.4, 100.0, 1.0, 0.0, 0.0, 38.1)
    assert len(clamp) == 2 and "centre" in clamp[1]
    dh = _cam_fixtures.dividing_head_solids(100.0, -40.0, 30.0, tailstock_x=50.0)
    assert len(dh) == 4
    w_tool = _cam_fixtures.tool_stack(6.35, 36.32, holder=_cam_fixtures.HolderKind.WELDON)
    assert "collar" in w_tool and w_tool["holder_radius"] == round(_cam_fixtures.WELDON_NOSE_RADIUS_MM, 3)
    sup = _cam_fixtures.parallel_support("p", (0.0, 50.0), (-3.175, 0.0), 10.0, 9.5)
    assert sup["min_contact_mm"] == round(_cam_fixtures.MIN_CONTACT_MM, 3)


def test_setup_by_program_prefers_run_reads_steps_ranges_and_single_cnc():
    """setup_by_program prefers explicit 'Run <name>' (and setup.programs/steps)
    over passing prose mentions in earlier setups, resolves range expressions,
    and falls back to a single CNC setup when program names sit in [[notes]]."""
    import _cam_fixtures

    # 1. Passing mention in Setup 1 ("Saw") vs "Run" in Setup 2 ("Mill", steps/instruction).
    plan = {
        "setups": [
            {
                "title": "Saw",
                "vise_hold": "other",
                "operations": [{"instruction": "Saw blank long enough for foo-01-width and foo-02-depth."}],
            },
            {
                "title": "Width",
                "vise_hold": {"vise": "vise-pm-6", "parallel_height_mm": 25.4},
                "operations": [{"instruction": "Run foo-01-width (T1)."}],
            },
            {
                "title": "Depth",
                "vise_hold": {"vise": "vise-pm-6", "parallel_height_mm": 25.4},
                "operations": [{"steps": [{"kind": "action", "text": "Run `foo-02-depth` (T1)."}]}],
            },
            {
                "title": "Walls",
                "vise_hold": {"vise": "vise-pm-6", "parallel_height_mm": 12.7},
                "datum": "Programs foo-03-walls-a to -05-walls-c.",
                "operations": [],
            },
        ]
    }
    names = ["foo-01-width", "foo-02-depth", "foo-03-walls-a", "foo-04-walls-b", "foo-05-walls-c"]
    mapped = _cam_fixtures.setup_by_program(plan, names)
    assert mapped["foo-01-width"]["title"] == "Width"
    assert mapped["foo-02-depth"]["title"] == "Depth"
    assert mapped["foo-03-walls-a"]["title"] == "Walls"
    assert mapped["foo-04-walls-b"]["title"] == "Walls"
    assert mapped["foo-05-walls-c"]["title"] == "Walls"

    # 2. Single CNC setup fallback (e.g. family plans listing programs in [[notes]]).
    single_cnc_plan = {
        "setups": [
            {"title": "CNC", "machine_ref": "pm-30mv", "vise_hold": {"vise": "vise-pm-6", "parallel_height_mm": 38.1}, "operations": []},
            {"title": "Bench", "vise_hold": "other", "operations": []},
        ]
    }
    mapped2 = _cam_fixtures.setup_by_program(single_cnc_plan, ["bar-01-a", "bar-02-b"])
    assert mapped2["bar-01-a"]["title"] == "CNC"
    assert mapped2["bar-02-b"]["title"] == "CNC"


def test_append_fixtures_handles_list_valued_vise_hold_and_preserves_jaw_x_tol():
    """List-valued vise_hold resolves uniform parallel_height_mm (and refuses
    mixed heights without an override), and vise_solids_from_jaws preserves
    keep-out jaw X placement tolerance."""
    import _cam_fixtures
    import _process_plans

    shop = _process_plans.load_shop()
    vise_rec = shop["workholding"]["vise-pm-6"]
    # Keep-out jaws wider than nominal jaw_width_mm (e.g. ±PLACE_TOL_MM inflation).
    wide_lo, wide_hi = -10.0, 170.0  # 180 mm > 158.6738 mm nominal
    fixed = {"name": "fixed jaw", "x": [wide_lo, wide_hi], "y": [0.0, 25.0], "z_top": 10.0}
    moving = {"name": "moving jaw", "x": [wide_lo, wide_hi], "y": [-50.0, -25.0], "z_top": 10.0}
    solids = _cam_fixtures.vise_solids_from_jaws(fixed, moving, vise_rec, 12.7)
    fj = next(s for s in solids if s["name"] == "the fixed jaw")
    assert fj["x"] == (wide_lo, wide_hi)

    # List-valued vise_hold with uniform parallel_height_mm emits vise bed + parallels.
    plan = {
        "parameters": {"par_h": 12.7},
        "tools": [{"id": "em", "ref": "endmill-carbide-3fl-1-4"}],
        "setups": [
            {
                "title": "Dual hold",
                "vise_hold": [
                    {"vise": "vise-pm-6", "parallel_height_mm": "{{process.par_h}}"},
                    {"vise": "vise-pm-6", "parallel_height_mm": "{{process.par_h}}"},
                ],
                "operations": [{"instruction": "Run p-01-cut."}],
            }
        ],
    }
    expect: list[list] = [
        ["p-01-cut", "keep_out", {"boxes": [fixed, moving]}],
    ]
    _cam_fixtures.append_fixtures(
        expect,
        programs=[("p-01-cut", ("op1",))],
        plan=plan,
        shop=shop,
        numbers={"em": 1},
    )
    fix = next(kw for prog, chk, kw in expect if prog == "p-01-cut" and chk == "fixtures")
    names = {s["name"] for s in fix["solids"]}
    assert {"the fixed jaw", "the moving jaw", "the vise bed", "the fixed-jaw parallel", "the moving-jaw parallel"} <= names

    # Varying parallel_height_mm in list-valued vise_hold refuses silently dropping the vise.
    plan["setups"][0]["vise_hold"][1]["parallel_height_mm"] = 25.4
    with pytest.raises(ValueError, match="varying parallel_height_mm"):
        _cam_fixtures.append_fixtures(
            [["p-01-cut", "keep_out", {"boxes": [fixed, moving]}]],
            programs=[("p-01-cut", ("op1",))],
            plan=plan,
            shop=shop,
            numbers={"em": 1},
        )


def test_infer_tool_stack_matches_haas_weldon_refs_and_isolates_non_endmills():
    """Haas 03-0074 (endmill-ferrous-1-2-var-5fl-long) and 03-0060 (4fl) select
    HolderKind.WELDON and their distinct projections without needing weldon_holder_gauge_mm;
    chamfer, ball, and reamer tools never fall through to end-mill projection keys."""
    import _cam_fixtures
    import _process_plans

    shop = _process_plans.load_shop()
    plan = {
        "parameters": {
            "half_mill_projection_mm": 36.32,
            "half_mill_long_projection_mm": 57.66,
            "quarter_mill_projection_mm": 44.45,
            "em_projection_mm": 50.0,
        },
        "tools": [
            {"id": "em-half", "ref": "endmill-ferrous-1-2-var-4fl"},
            {"id": "em-half-long", "ref": "endmill-ferrous-1-2-var-5fl-long"},
            {"id": "reamer-251", "ref": "reamer-0251"},
            {"id": "ball-quarter", "ref": "ball-endmill-carbide-2fl-1-4"},
            {"id": "chamfer", "ref": "chamfer-mill-90-1-2"},
        ],
    }
    short_w = _cam_fixtures.infer_tool_stack(plan, shop, "em-half", 12.7, top=0.0, z_min=-10.0)
    long_w = _cam_fixtures.infer_tool_stack(plan, shop, "em-half-long", 12.7, top=0.0, z_min=-10.0)
    assert short_w["holder_radius"] == round(_cam_fixtures.WELDON_NOSE_RADIUS_MM, 3)
    assert short_w["reach"] == pytest.approx(36.32)
    assert long_w["holder_radius"] == round(_cam_fixtures.WELDON_NOSE_RADIUS_MM, 3)
    assert long_w["reach"] == pytest.approx(57.66)

    # Reamer / ball / chamfer without their own projection parameter must NOT inherit
    # quarter_mill_projection_mm (44.45) or half_mill_projection_mm (36.32) or em_projection_mm (50.0).
    ream = _cam_fixtures.infer_tool_stack(plan, shop, "reamer-251", 6.3754, top=0.0, z_min=-5.0)
    ball = _cam_fixtures.infer_tool_stack(plan, shop, "ball-quarter", 6.35, top=0.0, z_min=-5.0)
    cham = _cam_fixtures.infer_tool_stack(plan, shop, "chamfer", 12.7, top=0.0, z_min=-2.0)
    assert ream["reach"] != pytest.approx(44.45) and ream["reach"] != pytest.approx(50.0)
    assert ball["reach"] != pytest.approx(44.45) and ball["reach"] != pytest.approx(50.0)
    assert cham["reach"] != pytest.approx(36.32) and cham["reach"] != pytest.approx(50.0)

    # gauge=0.0 avoids double-counting r8_collet_gauge_mm on the quill collar.
    nose_stack = _cam_fixtures.infer_tool_stack(
        {"parameters": {"r8_collet_gauge_mm": 6.3}, "tools": []},
        shop,
        "chamfer",
        6.35,
        top=0.0,
        z_min=-2.0,
        projection=31.75 + 6.3,
        holder=_cam_fixtures.HolderKind.R8,
        gauge=0.0,
    )
    assert nose_stack["collar"][1] == pytest.approx(
        round(31.75 + 6.3 + _cam_fixtures.QUILL_COLLAR_OVER_NOSE_MM, 3)
    )


def test_fixtures_top_clearance_keeps_side_floor_and_catches_overlap(tmp_path):
    """Per-solid ``top_clearance`` relaxes only vertical clearance above a solid
    while keeping full horizontal ``clearance`` beside it and catching overlap."""
    solid = {**_CLAMP, "top_clearance": 0.4}
    slim = {**_TOOL, "holder_radius": 3.175}
    # Overlap still fails (_CLAMP spans Z 10..30).
    assert [
        f.check
        for f in _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X25 Y0\nG1 Z15 F100\nG1 Z50\n"), [slim], [solid], clearance=1.0
        )
    ] == ["fixture"]
    # 0.5 mm vertically above _CLAMP (Z30.5) passes >= 0.4 mm top_clearance.
    assert (
        _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X25 Y0\nG1 Z30.5 F100\nG1 Z50\n"), [slim], [solid], clearance=1.0
        )
        == []
    )
    # 0.3 mm vertically above _CLAMP (Z30.3) fails the 0.4 mm top_clearance floor.
    assert [
        f.check
        for f in _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X25 Y0\nG1 Z30.3 F100\nG1 Z50\n"), [slim], [solid], clearance=1.0
        )
    ] == ["fixture_clearance"]
    # 0.5 mm horizontally beside _CLAMP still fails the 1.0 mm horizontal floor.
    assert [
        f.check
        for f in _gcode.check_fixtures(
            _program(tmp_path, "G0 Z50\nG0 X16.325 Y0\nG1 Z15 F100\nG1 Z50\n"), [slim], [solid], clearance=1.0
        )
    ] == ["fixture_clearance"]


def test_keep_out_solids_applies_z_shifts_to_boxes_circles_and_polys():
    """_keep_out_solids applies z_shifts uniformly across boxes, circles, and polys."""
    import _cam_fixtures

    checks = [
        (
            "prog",
            "keep_out",
            {
                "boxes": [{"name": "left clamp", "x": (0.0, 10.0), "y": (0.0, 10.0), "z_top": 5.0}],
                "circles": [{"name": "step clamp stud", "centre": (20.0, 0.0), "radius": 5.0, "z_top": 12.0}],
                "polys": [
                    {
                        "name": "clamp strap",
                        "points": [(0.0, 0.0), (10.0, 0.0), (10.0, 5.0)],
                        "z_top": 8.0,
                        "z_bottom": 0.0,
                    },
                    {
                        "name": "unshifted clamp",
                        "points": [(30.0, 0.0), (40.0, 0.0), (40.0, 5.0)],
                        "z_top": 4.0,
                    },
                ],
            },
        ),
    ]
    solids = _cam_fixtures._keep_out_solids(
        checks,
        z_shifts={"LEFT CLAMP": 2.5, "Step Clamp Stud": -1.5, "clamp strap": 3.0},
    )
    by_name = {s["name"]: s for s in solids}
    assert by_name["left clamp"]["z"] == (None, 7.5)
    assert by_name["step clamp stud"]["z"] == (None, 10.5)
    assert by_name["clamp strap"]["z"] == (0.0, 11.0)
    assert by_name["unshifted clamp"]["z"] == (None, 4.0)


def test_plan_projection_does_not_leak_setup_specific_keys():
    """Recipe-/setup-specific projection keys must not leak to unrelated tools via _plan_projection."""
    import _cam_fixtures
    import _process_plans

    shop = _process_plans.load_shop()
    plan = {
        "parameters": {
            "cross_projection_min_mm": 28.0,
            "foot_drill_projection_mm": 76.2,
            "m_through_projection_mm": 107.95,
            "quarter_mill_insert_projection_mm": 44.45,
        },
        "tools": [
            {"id": "em-quarter", "ref": "endmill-carbide-3fl-1-4"},
            {"id": "drill-13-32", "ref": "drill-13-32"},
            {"id": "drill-27-64", "ref": "drill-27-64"},
        ],
    }
    em = _cam_fixtures.infer_tool_stack(plan, shop, "em-quarter", 6.35, top=0.0, z_min=-10.0)
    d13 = _cam_fixtures.infer_tool_stack(plan, shop, "drill-13-32", 10.31875, top=0.0, z_min=-50.0, shape="drill")
    d27 = _cam_fixtures.infer_tool_stack(plan, shop, "drill-27-64", 10.7156, top=0.0, z_min=-50.0, shape="drill")
    assert em["reach"] != pytest.approx(44.45)
    assert d13["reach"] > 80.0 and d13["reach"] != pytest.approx(76.2)
    assert d27["reach"] != pytest.approx(107.95)


def test_a_collet_half_inch_end_mill_stands_out_the_plans_least_projection():
    """A 1/2 in end mill in the R8 collet takes the plan's half_mill_projection_min_mm
    (the brass plans pin 27.94, #4079), not the tool record's flute length."""
    import _cam_fixtures
    import _process_plans

    shop = _process_plans.load_shop()
    plan = {
        "parameters": {"half_mill_projection_min_mm": 27.94},
        "tools": [{"id": "em-half", "ref": "endmill-carbide-3fl-1-2"}],
    }
    em = _cam_fixtures.infer_tool_stack(plan, shop, "em-half", 12.7, top=0.0, z_min=-5.0)
    assert em["reach"] == pytest.approx(27.94)


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_every_cam_recipe_declares_fixtures(stem):
    """Every CAM-enrolled recipe (#4211) emits ``fixtures`` expectations
    covering every non-tap_stop cutting program in ``PROGRAMS``, with non-empty
    tool stacks and at least one workholding solid (or ``vise`` dict). Runs on
    drawing requirement manifests (no SolidWorks, no FreeCAD)."""
    import tomllib
    import _process_plans
    import export_features

    recipe = _cam_programs.load_recipe(stem)
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    shop = _process_plans.load_shop()
    family = _process_plans.family_parts(stem)
    if family:
        features = {pid: export_features.requirement_manifest(part) for pid, part in family.items()}
        views = {pid: _process_plans.part_view(plan, pid) for pid in family}
        steps = {pid: f"{part}.step" for pid, part in family.items()}
        ctx = recipe.context(features, views, shop, steps)
    else:
        features = export_features.requirement_manifest(stem)
        ctx = recipe.context(features, plan, shop, f"{stem}.step")
    checks = recipe.expectations(ctx)
    tap_progs = {prog.partition("@")[0] for prog, check, _kw in checks if check == "tap_stop"}
    cut_progs = {name for name, _ops in recipe.PROGRAMS} - tap_progs
    fix_checks = [(prog, kw) for prog, check, kw in checks if check == "fixtures"]
    fix_progs = {prog.partition("@")[0] for prog, _kw in fix_checks}
    missing = sorted(cut_progs - fix_progs)
    assert not missing, f"{stem}: cutting programs missing fixtures checks: {missing}"
    for prog, kw in fix_checks:
        assert kw.get("tools"), f"{stem}/{prog}: fixtures check declares no tools"
        assert kw.get("solids") or kw.get("vise"), f"{stem}/{prog}: fixtures check declares no solids or vise"


def test_cam_nc_manifest_records_source_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#4537: cam_nc writes git HEAD as ``source_commit`` inside manifest.json."""
    import hashlib
    import json
    from types import SimpleNamespace

    commit = cam_nc._source_commit()
    assert re.fullmatch(r"[0-9a-f]{40,64}", commit)

    stem = "ch_rocker_strap"
    prog = "ch-rocker-strap-01-face-1-rough"
    step = tmp_path / "part.step"
    step.write_text("ISO-10303-21;\n", encoding="utf-8")
    features = tmp_path / "features.toml"
    features.write_text(
        f'step_sha256 = "{hashlib.sha256(step.read_bytes()).hexdigest()}"\n',
        encoding="utf-8",
    )
    plan = tmp_path / "plan.toml"
    plan.write_text("[parameters]\n", encoding="utf-8")
    recipe_path = tmp_path / "cam.py"
    recipe_path.write_text(f'STEM = "{stem}"\nPROGRAMS = [("{prog}", ())]\n', encoding="utf-8")
    post = tmp_path / "post.py"
    post.write_text("# post\n", encoding="utf-8")
    processor = tmp_path / "processor.py"
    processor.write_text("# processor\n", encoding="utf-8")
    fake_recipe = SimpleNamespace(
        STEM=stem,
        PROGRAMS=((prog, ()),),
        context=lambda _f, _p, _s, _st: {},
        expectations=lambda _ctx: [(prog, "air_feed", {"z_top": 0.0})],
    )

    def fake_run_freecad(_recipe, _ctx, _programs, staging, _fc, _log):
        posted = staging / f"{prog}.nc"
        posted.write_text("G20\nG0 X0 Y0 Z0.2\nG1 Z-0.1 F5\nG0 Z0.2\nM2\n", encoding="utf-8")
        return {
            "files": [str(posted)],
            "freecad_version": "26.3.0",
            "post": str(post),
            "processor": str(processor),
        }

    monkeypatch.setattr(
        cam_nc._cam_programs,
        "cam_inputs",
        lambda _s, _o: {"features": features, "step": step, "plan": plan, "recipe": recipe_path},
    )
    monkeypatch.setattr(cam_nc._cam_programs, "load_recipe", lambda _s: fake_recipe)
    monkeypatch.setattr(cam_nc._features_provenance, "require_current", lambda _p, _o: None)
    monkeypatch.setattr(cam_nc._process_plans, "family_parts", lambda *_args: {})
    monkeypatch.setattr(
        cam_nc._process_plans,
        "load_shop",
        lambda: {"machines": {"pm-30mv": {"travel_mm": {"x": 500.0, "y": 180.0, "z": 350.0}}}},
    )
    monkeypatch.setattr(cam_nc, "resolve_freecadcmd", lambda: tmp_path / "freecadcmd")
    monkeypatch.setattr(cam_nc, "run_freecad", fake_run_freecad)
    monkeypatch.setattr(cam_nc, "verify", lambda _checks, _dir: [])
    monkeypatch.setattr(cam_nc, "printed_coordinate_findings", lambda _p, _d, _dir: [])
    monkeypatch.setattr(cam_nc, "handoff_findings", lambda _p, _dir: [])
    monkeypatch.setattr(cam_nc, "travel_findings", lambda _dir, _c, _t: [])
    monkeypatch.setattr(cam_nc, "_source_commit", lambda: "f" * 40)
    monkeypatch.setenv(cam_nc._as_machined.SKIP_ENV, "skip")

    assert cam_nc.main([stem, "--out", str(tmp_path)]) == 0
    manifest = json.loads(
        (_cam_programs.nc_dir(stem, tmp_path) / _cam_programs.MANIFEST_NAME).read_text(encoding="utf-8")
    )
    assert manifest["source_commit"] == "f" * 40
    assert list(manifest["programs"]) == [f"{prog}.nc"]

    # Missing git executable fails loud rather than writing a bogus commit.
    monkeypatch.undo()
    monkeypatch.setattr(cam_nc.shutil, "which", lambda _name: None)
    with pytest.raises(RuntimeError, match="git executable not found"):
        cam_nc._source_commit()

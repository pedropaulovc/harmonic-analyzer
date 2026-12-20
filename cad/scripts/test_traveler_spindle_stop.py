"""No printed traveler text puts a spindle start or stop down to the controller.

The mill's FluidNC has no spindle class (cad/config/shop-equipment/cnc.toml,
``cnc.pm-30mv-controller``: NoSpindle, the speed set by hand), so a file's
``M5``, an ``M0`` stop, Feed Hold, Reset and a file's end all leave the
spindle turning. The standing page's Spindle row says so once, as the general
safety note, and the steps do not repeat it (owner ruling 2026-12-20, #2144,
reversing the 2026-12-09 per-step clause of #4346). Text such as "Spindle stopped (`M5`)", "the file ends with the spindle
stopped" or "Reset (the spindle stops)" tells the builder a stop happened
that did not, so this test refuses it in every string prechips prints from a
plan or from the shop directory. ``M5`` stays in the files and in MDI lines:
it is harmless, and right if a spindle relay is ever wired.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator

import pytest

import _process_plans
from test_traveler_code_spans import plan_text, shop_text

SWITCH = r"(?!\s+at\s+its\s+switch)"
CONTROLLER_STOP = re.compile(
    "|".join(
        (
            # the stop credited to M5: "Spindle stopped (`M5`)", "`M5`, spindle stopped"
            r"spindle\s+(?:stopped|stops|off)\s*\(`M5`\)",
            r"stop\s+the\s+spindle\s*\(`M5`\)",
            r"`M5`\)?,?\s+(?:the\s+)?spindle\s+(?:stopped|stops|off)" + SWITCH,
            r"`M5`[^.;:]{0,15}\bstops\s+the\s+spindle",
            # credited to Reset or Feed Hold
            r"(?:Feed\s+Hold|Reset)[^.;]{0,20}\bspindle\s+stops",
            # credited to an M0 stop
            r"`M0`\)?:?,?\s+(?:stop,\s+)?(?:the\s+)?spindle\s+(?:off|stopped)" + SWITCH,
            r"`M0`\s+\((?:the\s+)?spindle\s+off",
            # credited to the file's end
            r"\b(?:ends?|ended)\s+(?:with\s+)?(?:the\s+\w+\s+(?:raised|lifted)(?:\s+clear)?\s+and\s+)?"
            r"(?:the\s+)?spindle\s+(?:stopped|off)" + SWITCH,
            r"\bended,\s+(?:the\s+)?spindle\s+(?:stopped|off)" + SWITCH,
            r"\bended\s+and\s+(?:the\s+)?spindle\s+(?:has\s+)?(?:stopped|off)" + SWITCH,
            # a stop or the file's end described as leaving the spindle stopped
            r"\b(?:stop|stops|pauses|paused|file's\s+end)\b(?:[^.;]|\.\d){0,40}?\bspindle\s+(?:stopped|off)\b"
            + SWITCH,
            r"\b(?:ending|(?:run|file|it|program)\s+ends)\b(?:[^.;{]|\.\d|\{\{[^}]*\}\}){0,80}?"
            r"\bspindle\s+(?:stopped|off)\b" + SWITCH,
            r"\blifts\b(?:[^.;]|\.\d){0,40}\bstops\s+the\s+spindle",
            # a start credited to the file or to an MDI M3
            r"\b(?:file|`M3`|Cycle\s+Start)\s+(?:re)?starts\s+the\s+spindle",
            r"\bMDI\s+`M3`,\s+set\b",
            r"\bset\s+\d+,\s+`M3`",
            # an `M3` typed by hand, then a feed, with no switch-on between
            r"`M3(?:\s+S\d+)?`(?:(?!spindle\s+on)[\s\S]){0,400}?`G1\s",
        )
    ),
    re.IGNORECASE,
)


# A step that says again what the Spindle row says (owner ruling 2026-12-20):
# the R60-era "spindle off at its switch, stopped" clause or a pointer to the
# row. Switching the spindle on stays a step's own action.
STANDING_REPEAT = re.compile(
    r"\bspindle\s+(?:switched\s+)?off\s+at\s+its\s+switch|\bSpindle\s+row\b",
    re.IGNORECASE,
)


def repeat_findings(texts: Iterator[tuple[str, str]]) -> list[str]:
    return [
        f"{where}: {m[0]!r} repeats the standing page's Spindle row (owner ruling 2026-12-20)"
        for where, text in texts
        for m in STANDING_REPEAT.finditer(text)
    ]


def findings(texts: Iterator[tuple[str, str]]) -> list[str]:
    return [
        f"{where}: {m[0]!r} credits the controller with starting or stopping the spindle (cnc.toml: NoSpindle)"
        for where, text in texts
        for m in CONTROLLER_STOP.finditer(text)
    ]


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_no_plan_credits_the_controller_with_a_spindle_stop(stem: str) -> None:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    texts = list(plan_text(plan, stem))
    assert findings(iter(texts)) + repeat_findings(iter(texts)) == []


@pytest.mark.parametrize("path", _process_plans.shop_files(), ids=lambda p: p.name)
def test_no_shop_text_credits_the_controller_with_a_spindle_stop(path) -> None:
    shop = tomllib.loads(path.read_text(encoding="utf-8"))
    assert findings(shop_text(shop, path.name)) == []


SPINDLE_NOTE = (
    "FluidNC cannot stop the PM-30MV spindle: a file's end or its `M5`, an `M0` or `M6` stop, Feed Hold and Reset "
    "all leave it turning, and a file's `M3` does not start it. Switch the spindle off at its switch and wait for it "
    "to stop before any hands-in step: hands, a tool swap, a probe, a gauge or a feeler."
)


def test_the_standing_page_states_the_spindle_rule_once() -> None:
    """The one place the builder reads that only the switch stops the spindle
    (owner ruling 2026-12-20): the mill section's Spindle row."""
    standing = tomllib.loads(
        next(p for p in _process_plans.shop_files() if p.name == "standing.toml").read_text(encoding="utf-8")
    )
    rows = {
        row[0]: row[1]
        for block in (standing["notes"].values() if isinstance(standing["notes"], dict) else standing["notes"])
        for row in block.get("rows", [])
    }
    assert rows["Spindle"].startswith(SPINDLE_NOTE)


@pytest.mark.parametrize(
    "text",
    [
        "Spindle stopped (`M5`): the arbor in.",
        "The file ends with the spindle stopped and the drill raised clear.",
        "The file ends with the drill raised and the spindle stopped.",
        "it ends spindle stopped, the cutter at Y-.2000.",
        "p-01 has ended with the spindle stopped, T1 raised.",
        "Feed Hold, then Reset (the spindle stops); jog Z up.",
        "The file then stops (`M0`): spindle off, the saw raised clear.",
        "At its `M0` (spindle off, cutter retracted): unclamp.",
        "At p-07's `M0` stop, the spindle stopped: look at the saw.",
        "Both unbroken: Cycle Start (the file restarts the spindle; 100 still set).",
        "Z to the noted Z + .035. MDI `M3`, set 900 rpm by hand.",
        "At its stop (end mill 1.50 up, spindle stopped) move the two clamps.",
        "then it lifts 1.50, stops the spindle and pauses: try the tube.",
        "The file then lifts the saw clear and stops the spindle (`M0`).",
        "At the `M6 T4` stop (the file paused, the spindle off, T1 raised clear), check it.",
        "one space a run (rough, finish), ending spindle stopped, the cutter clear at Y-1.0000.",
        "Each run ends with the cutter at Y-.5000, clear of the outside, and the spindle stopped.",
        "its last lines lift T3 and stop the spindle (`M5`).",
        "`G0 Z.5000`, `M5`, spindle stopped: probe in.",
        "console `M6 T5`; set 1600, `M3`; `G0 X.5000 Y-.5000`, `G1 Z-.2000 F3.2`.",
        "MDI `G0 X.3672 Y0 Z.0394`, `M3 S400`, `G1 Z-.6841 F1.6`, `G0 Z.3937`, `M5`.",
        "p-07 has ended, spindle off; probe in.",
        "When the file has ended and the spindle has stopped, still clamped: blow clean.",
    ],
)
def test_a_controller_stop_is_caught(text: str) -> None:
    assert findings(iter([("op", text)])) != []


@pytest.mark.parametrize(
    "text",
    [
        "The file ends with the drill raised clear; spindle off at its switch, stopped.",
        "Spindle switched off at its switch; back the tailstock away.",
        "Spindle row first. The stub arbor in.",
        "After space 8, as the Spindle row: calipers over 3 teeth.",
    ],
)
def test_a_step_repeating_the_spindle_row_is_caught(text: str) -> None:
    assert repeat_findings(iter([("op", text)])) != []


def test_switching_the_spindle_on_is_no_repeat() -> None:
    assert repeat_findings(iter([("op", "`G0 Z.0394`; spindle on at its switch, set 400, hands clear.")])) == []


@pytest.mark.parametrize(
    "text",
    [
        "The file ends with the drill raised clear.",
        "The file then stops (`M0`), the saw raised clear.",
        "At the `M0`: look at the saw.",
        "MDI: `G0 Z1.0000`, `M5`. Try the shaft again.",
        "`G1 Z-.1000`, `G0 Z.5000`, `M5`; gauge again.",
        "Run p-07-tap: `M6 T7`, the tap guide in the collet, spindle off; the file ends Idle over the hole.",
        "On chatter: Feed Hold and stop the spindle.",
        "Both unbroken: hands clear, spindle on at its switch (100 still set), Cycle Start.",
        "MDI: `M3 S1050`, `G0 X.5000 Y-.2500`, `G0 Z.0394`.",
        "At its stop (end mill 1.50 up): move the two clamps.",
        "Every few strokes stop the spindle and mike it at three stations.",
        "`G0 Z.0394`, `M3 S400`; spindle on at its switch, set 400, hands clear; `G1 Z-.6841 F1.6`.",
        "`G0 Z.5000`, `M5`. Z0 stands.",
    ],
)
def test_switch_wording_passes(text: str) -> None:
    assert findings(iter([("op", text)])) == []

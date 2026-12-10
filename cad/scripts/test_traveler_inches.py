"""Every traveler prints in inches, as every NC program is posted (G20).

Owner ruling (2026-11-29): every NC program is posted in G20 inches and every
controller value a traveler prints is in inches; the whole traveler is inch,
with no G20/G21 switching. ``_gcode.check_inches`` holds the posted files to
it; this holds the plans and their pictures, the text the operator reads and
types from: across every printed string of an enrolled plan (its data
fields, the keys ending ``_mm`` that prechips computes with, are not printed)
and the text of every picture beside it,

- no ``G20`` or ``G21``: nothing switches the controller's units, and the
  standing instructions state them once;
- no binding prints a ``*_mm`` key in millimetres: it takes the ``in``
  prefix (``{{process.x_mm:in.4dot}}``), which prints it in inches;
- no length is marked ``mm`` (a number, or a binding, followed by "mm");
- an axis word with a written value (``G10 L20 P1 Y-.1000``, ``MDI G0
  X-1.0236``, "level 1 (Z .9700)") is zero or carries the posted file's four
  places, so it reads as the inch value the controller holds;
- no ``$#`` and no ``G10 L2``: FluidNC reports ``$#`` in mm whatever the
  modal units (``report_inches`` is off), while G10 L2 reads its value in the
  modal G20 inches, so "G10 L2 P1 Z<that Z − d>" would mix them. A zero is
  shifted instead at the stopped tool with ``G10 L20 P1 Z<the DRO Z + d>``,
  the DRO being CNCjs's work position, which it shows in the modal units
  (Main 2026-11-29, option B). The standing page's "Shifting a zero" row
  says which way the sign moves the zero, and a step does not say it again
  (rule T18, ``printed_text.STANDING_REPEATS``); an effect printed anywhere
  must agree with the sign
  (:func:`test_a_g10_l20_shift_moves_the_zero_the_way_l2_did`).
- every feed prechips prints from a shop setting is in inches (a per-rev
  feed ``in/rev``, a per-tooth one ``in/min``), and every lathe op fed per
  rev either names its handwheel or declares a power feed the lathe gives and
  its record says how to set (owner 2026-11-30;
  :func:`test_every_lathe_power_feed_prints_its_gearbox_setting`).
"""

from __future__ import annotations

import functools
import re
import tomllib
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

import pytest

import _process_plans
import _shop_equipment

UNIT_WORD = re.compile(r"\bG2[01]\b")
# FluidNC's offsets report and the offset set from it.
OFFSET_READ = re.compile(r"\$#|\bG10 L2 ")
# A zero shifted at the stopped tool: G10 L20 P1 A<the DRO A ± d>, then any
# effect it names in the same string.
SHIFT = re.compile(r"G10 L20 P1 ([XYZ])<the DRO \1 ([+−-]) ")
SHIFT_EFFECT = re.compile(r"\b(lowers|raises) Z0\b|\b[XY]0 (?:\S+ )?toward ([+−-])[XY]\b")
# A binding of a millimetre key (a length, or a feed per minute) printed
# without the ``in`` prefix. A ``*_count_mm`` key is a count and a
# ``*_deg_mm`` key an angle (the feature flattener suffixes every feature
# value _mm), not a length.
MM_BINDING = re.compile(r"\{\{(?:cad|process|view)\.(?:[a-z0-9_]+\.)?[a-z0-9_]*(?<!_count)(?<!_deg)_mm(?:_min)?(?::(?!in\b|in\.)[^}]*)?\}\}")
# An axis or feed word whose value is a binding: it must print inches, from a
# ``*_in`` key or through the ``in`` prefix (a key named without its unit,
# ``cad.bore_from_a``, holds millimetres).
WORD_BINDING = re.compile(r"(?<![\w.{-])[XYZF]\s?[−-]?\{\{(?:cad|process|view)\.(?:[a-z0-9_]+\.)?([a-z0-9_]+)(?::([^}]*))?\}\}")
# A length marked in millimetres: "24.638 mm", "{{...}} mm" (not "px/mm").
MM_LENGTH = re.compile(r"(?:\d|\}\})\s?mm\b(?!/)")
# An axis word with a written value: X, Y or Z then a number, not a size
# ("X 2 in"), a scale, a part number's letter ("A 1B12-Y324") or a standard
# ("ASME Y14.5").
AXIS_WORD = re.compile(r"(?<![\w.{-])(?<!ASME )([XYZ])\s?([−-]?(?:\d*\.\d+|\d+))(?!\d|\.\d|\s?(?:px|°|in\b))")
_SVG = "{http://www.w3.org/2000/svg}"
# A metric marking the operator reads off a bought tool or gauge (not a
# controller value), by plan: the exact text, which may stay marked mm, and
# why. Nothing else in a traveler is marked mm.
_AIR = "the AVL055 air chamfer tool's own depth dial, set in mm"
_DTI = "a reading off the shop's lever indicator (gauges.dti), graduated in 0.001 mm"
_HEX = "the bought metric hex bit or key for the M8 socket screw, and its catalogue id"
_CHAMFER = {"inserts, depth 0.2 mm": _AIR}
_ER16 = "the bought ER16 collet's metric size, as sold"
_M8_HEX = {
    "hex-bit-5mm": _HEX,
    "5 mm hex bit": _HEX,
    "Lever indicator, 0.001 mm": _DTI,
}
# The slitting saw's arbor: its M8 screw's key, and the saw's runout on the DTI.
_SLITTING_SAW = {"× {{process.saw_axial_reading_per_in_mm:.1f}} mm": _DTI, "(5 mm hex key)": _HEX}
# A rod collet session member's ER-32 collet, bought and marked by its metric
# size: the plan's key, its Tools row and its pictures' label.
_ER32 = "an ER-32 collet's own size marking (holders.er32-collets-maritool)"


def _er32(size: int) -> dict[str, str]:
    return {"{{process.collet_mm:d}} mm": _ER32, f"ER-32 collet, {size} mm": _ER32, f"{size} mm collet": _ER32}


METRIC_MARKINGS: dict[str, dict[str, str]] = {
    "ch_amplitude_bar": _M8_HEX
    | _SLITTING_SAW
    | {"±{{process.sweep_zero_return_mm:.3f}} mm": _DTI, "{{process.saw_axial_nominal_mm:.3f}} mm": _DTI},
    "ch_channel_lever": _CHAMFER,
    "ch_connecting_rod": _M8_HEX | _SLITTING_SAW | _CHAMFER | {"{{process.slot_saw_axial_nominal_mm:.3f}} mm": _DTI},
    "ch_pivot_shaft": {"Lever indicator, 0.001 mm": _DTI, "0.025 mm": _DTI} | _er32(7),
    "ch_fulcrum_shaft": _er32(7),
    "mg_magnifying_lever": _er32(7),
    "mg_magnifying_vertical_rod": _er32(7),
    "mg_wheel_axle": _er32(5),
    "ch_fulcrum_keeper": _CHAMFER,
    "ch_pivot_bracket": _CHAMFER,
    "ch_rocker_strap_tl_sub_plate": _CHAMFER,
    "dt_arbor_pedestal": _CHAMFER,
    "dt_cone_swing_platform": _CHAMFER,
    "dt_cone_gear": {
        "{{process.bar_tir_mm:.3f}} mm": _DTI,
        "{{process.cutter_side_tir_mm:.3f}} mm": _DTI,
        "{{process.space_runout_mm:.3f}} mm": _DTI,
        "{{process.arbor_tir_mm:.3f}} mm": _DTI,
        "(0.008 mm)": _DTI,
        "its reticle in .1 mm divisions": "the bought 10x loupe's own reticle marking",
    },
    "dt_cone_gear_tl_keyed_arbor": {
        "endmills-1mm-2fl": "the owned metric end mills' inventory key",
        "box label 1.00 mm": "the owned end mills' box label (owner ruling A2 names them)",
    },
    "dt_cone_pivot_post": {"0.05 mm on the lever indicator": _DTI, "0.025 mm on the lever indicator": _DTI, "0.127 mm on the lever indicator": _DTI},
    "dt_cone_tip_block": _M8_HEX | _CHAMFER | {"hex socket screw, 5 mm": _HEX},
    "dt_crank_arm": _CHAMFER,
    "dt_cylinder_gear": {
        "{{process.arbor_tir_mm:.3f}} mm": _DTI,
        "{{process.stack_tir_mm:.3f}} mm": _DTI,
        "{{process.cutter_side_tir_mm:.3f}} mm": _DTI,
        "{{process.saw_side_tir_mm:.3f}} mm": _DTI,
        "{{cad.tips_runout_max_mm:.3f}} mm": _DTI,
    },
    "dt_cylinder_gear_tl_gang_arbor": {"{{process.seat_play_max_mm:.3f}} mm": _DTI},
    "dt_crankshaft": {
        "Lever indicator, 0.001 mm": _DTI,
        "{{process.dti_x0_mm:.3f}} mm": _DTI,
        "{{process.pin_level_dti_mm:.2f}} mm": _DTI,
    }
    | _er32(12),
    "fr_harmonic_base": {
        "ER16 4.5 mm": _ER16,
        "ER16 5.5 mm": _ER16,
        "er16-collet-4-5mm": "the bought ER16 collet's catalogue id",
        "er16-collet-5-5mm": "the bought ER16 collet's catalogue id",
        "chuck's collet 5.5 mm": _ER16,
        "ER16 collet 4.5 mm": _ER16,
    },
    "fr_tube_frame": {"its reticle in .1 mm divisions": "the bought 10x loupe's own reticle marking"},
    "fr_top_frame": {
        "ER16 collet 4.5 mm": _ER16,
        "er16-collet-4-5mm": "the bought ER16 collet's catalogue id",
        "inserts, depth 1.5 mm": _AIR,
    },
    "dt_pinion_bracket": _CHAMFER,
    "dt_pinion_pivot_block": _CHAMFER,
    "dt_pinion_handle": _er32(7),
    "dt_pinion_lift_rod": _er32(7),
    "dt_pinion_pivot_shaft": _er32(7),
    "mg_magnifying_bracket": _CHAMFER,
    "mg_wheel_bar": _CHAMFER,
    "ms_stick": _CHAMFER
    | {
        "0.1 mm flat tip": "the ESAO engraving bit's own tip marking",
        "the 0.1 mm flat": "the ESAO engraving bit's own tip marking",
        "0.1 mm tip": "the ESAO engraving bit's own tip marking",
    },
    "ms_stop_block": _CHAMFER,
    "pd_platen": _CHAMFER,
    "pd_platen_bottom_guide": _CHAMFER,
    "pd_platen_guide": _CHAMFER,
    "pd_support_bar": _CHAMFER,
    "pd_rack_pinion": {
        "{{process.od_tir_mm:.3f}} mm on the indicator": _DTI,
        "{{process.axis_agree_mm:.3f}} mm on the indicator": _DTI,
        "{{process.cutter_side_tir_mm:.3f}} mm on the indicator": _DTI,
        "{{cad.tips_runout_max_mm:.3f}} mm on the indicator": _DTI,
    },
    "pd_transgear_feed_pinion": {
        "{{process.tir_mm:.3f}} mm on the indicator": _DTI,
        "{{process.cutter_side_tir_mm:.3f}} mm on the indicator": _DTI,
        "{{process.step_zero_mm:.3f}} mm on the indicator": _DTI,
        "{{cad.tips_runout_max_mm:.3f}} mm on the indicator": _DTI,
    },
    # #4372: the faces' swing and the bore's tilt, read on the 1 µm indicator.
    "pd_transgear_disc_hub": {
        "0.010 mm on the indicator": _DTI,
        "0.025 mm on the indicator": _DTI,
        "0.004 mm on the indicator": _DTI,
        "0.002 mm on the indicator": _DTI,
    },
    "pd_transgear_arm_plate": _CHAMFER,
    "pd_transgear_knob_bush": {
        "{{process.pin_tilt_reading_max_mm:.3f}} mm on the 0.001 mm indicator": _DTI,
        "{{process.pin_tilt_reading_max_mm:.3f}} mm in Op 120": _DTI,
    },
    "pn_pen_frame": _CHAMFER,
    "pn_pen_hanger": _CHAMFER,
    "pn_pen_rod": {
        "5 x 5 mm C36000 brass key stock": "the bought DIN 6880 key stock's metric size",
        "c360-square-5mm-key": "the stock catalogue id",
        "The 5 mm brass key stock": "the bought DIN 6880 key stock's metric size",
        "from the 5 mm brass key stock": "the bought DIN 6880 key stock's metric size",
    },
    "pn_pen_v_block": _CHAMFER,
    "sh_column_clamp": {"set its depth to 0.2 mm": _AIR},
}


def printed(value: object, where: str) -> Iterator[tuple[str, str]]:
    """(where, text) for each printed string: a key in millimetres (``_mm``,
    ``_mm_min``, ``_mm_rev``) holds data prechips computes with, not text it
    prints."""
    if isinstance(value, str):
        yield where, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if not re.search(r"_mm(?:_|$)", key):
                yield from printed(item, f"{where}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from printed(item, f"{where}[{i}]")


def picture_text(path: Path) -> Iterator[tuple[str, str]]:
    root = ET.parse(path).getroot()
    for i, text in enumerate(root.iter(f"{_SVG}text")):
        yield f"{path.name}<text {i}>", "".join(text.itertext())


def findings(texts: Iterator[tuple[str, str]], markings: dict[str, str] | None = None) -> list[str]:
    found = []
    for where, text in texts:
        for marking in markings or {}:
            text = text.replace(marking, "")
        found += [f"{where}: {m[0]} switches the controller's units" for m in UNIT_WORD.finditer(text)]
        found += [f"{where}: {m[0]} prints millimetres" for m in MM_BINDING.finditer(text)]
        found += [f"{where}: {text[max(0, m.start() - 24):m.end()]!r} is marked mm" for m in MM_LENGTH.finditer(text)]
        for m in AXIS_WORD.finditer(text):
            value = m[2].replace("−", "-")
            if float(value) != 0 and len(value.partition(".")[2]) != 4:
                found.append(f"{where}: {m[0]} is not an inch value to four places")
        for m in WORD_BINDING.finditer(text):
            key, spec = m[1], m[2] or ""
            if not (spec.startswith("in") or key.endswith(("_in", "_mm", "_mm_min"))):
                found.append(f"{where}: {m[0]} prints a key not named in inches without the in prefix")
        found += [f"{where}: {m[0].strip()} reads or sets G54 in FluidNC's report units (mm)" for m in OFFSET_READ.finditer(text)]
        shifts = list(SHIFT.finditer(text))
        for m, after in zip(shifts, [*(s.start() for s in shifts[1:]), len(text)]):
            effect = SHIFT_EFFECT.search(text, m.end(), after)
            # "+ d" makes the stopped tool read d higher: the zero moved d
            # toward −: Z0 lower, X0 toward −X.
            wanted = ("lowers", "−") if m[2] == "+" else ("raises", "+")
            if effect is not None and (effect[1] or effect[2].replace("-", "−")) not in wanted:
                found.append(f"{where}: {m[0]}…> {effect[0]}: the sign moves the zero the other way")
    return found


def plan_findings(stem: str) -> list[str]:
    path = _process_plans.plan_path(stem)
    texts = list(printed(tomllib.loads(path.read_text(encoding="utf-8")), "plan"))
    for svg in sorted((path.parent / "diagrams").glob("*.svg")):
        texts += picture_text(svg)
    return findings(iter(texts), METRIC_MARKINGS.get(stem))


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_traveler_prints_controller_values_in_inches(stem: str) -> None:
    assert plan_findings(stem) == []


def test_millimetre_controller_values_are_caught() -> None:
    plan = {
        "setups": [{
            "operations": [{
                "instruction": "MDI G0 X-26.000, then send G20: the DRO reads inches.",
                "instruction_detailed": "G10 L20 P1 Y-2.540; face to Z {{cad.top_mm:.3f}} mm.",
                "inspection": "Level 1 (Z 24.638 mm); the hole at Y{{process.y_mm}}.",
            }],
            "envelope": {"x_span_mm": ["{{process.length_mm}}"]},
        }],
    }
    assert findings(printed(plan, "plan")) == [
        "plan.setups[0].operations[0].instruction: G20 switches the controller's units",
        "plan.setups[0].operations[0].instruction: X-26.000 is not an inch value to four places",
        "plan.setups[0].operations[0].instruction_detailed: {{cad.top_mm:.3f}} prints millimetres",
        "plan.setups[0].operations[0].instruction_detailed: 'ce to Z {{cad.top_mm:.3f}} mm' is marked mm",
        "plan.setups[0].operations[0].instruction_detailed: Y-2.540 is not an inch value to four places",
        "plan.setups[0].operations[0].inspection: {{process.y_mm}} prints millimetres",
        "plan.setups[0].operations[0].inspection: 'Level 1 (Z 24.638 mm' is marked mm",
        "plan.setups[0].operations[0].inspection: Z 24.638 is not an inch value to four places",
    ]
    inch = {
        "instruction": "MDI G0 X-1.0236. G10 L20 P1 Y-.1000, then Z0; face to Z {{cad.top_mm:in.4dot}}"
        " in levels of {{process.step_mm:in.3dot}}, the 2 in parallels at 4 px/mm, X 2 in long.",
    }
    assert findings(printed(inch, "plan")) == []
    # An MDI feed from a mm/min key, a position from a key named without
    # its unit: both print millimetres under G20.
    mdi = {"instruction": "MDI G1 X{{cad.bore_from_a:.3f}} F{{process.drill_feed_mm_min:.1f}}; Y{{cad.row_in:.4dot}}."}
    assert findings(printed(mdi, "plan")) == [
        "plan.instruction: {{process.drill_feed_mm_min:.1f}} prints millimetres",
        "plan.instruction: X{{cad.bore_from_a:.3f}} prints a key not named in inches without the in prefix",
    ]
    # A listed marking stays; the same length elsewhere does not.
    tool = {"instruction": "The deburr tool set to depth 0.2 mm; the edge 0.2 mm wide."}
    assert findings(printed(tool, "plan"), {"depth 0.2 mm": "the tool's dial"}) == [
        "plan.instruction: 'ool set to ; the edge 0.2 mm' is marked mm",
    ]


def _fluidnc_g10(l: int, offset: float, machine: float, tlo: float, value: float) -> float:
    """The G54 offset FluidNC v4.1.1 stores (GCode.cpp 1292-1295): L2 the value, L20
    the machine position less the tool length offset less the value."""
    return value if l == 2 else machine - tlo - value


@pytest.mark.parametrize(("offset", "machine", "tlo", "d"), [(-6.1234, -2.5000, -1.3125, 0.0100), (-3.0, -0.75, 0.4, 1.0)])
def test_a_g10_l20_shift_moves_the_zero_the_way_l2_did(offset: float, machine: float, tlo: float, d: float) -> None:
    # The DRO's work position at the stopped tool.
    dro = machine - tlo - offset
    # L2 Z<that Z − d>, Z0 lower, is L20 Z<the DRO Z + d>; L2 Z<that Z + d>,
    # Z0 higher, is L20 Z<the DRO Z − d>. Whatever tool is in.
    lower = _fluidnc_g10(2, offset, machine, tlo, offset - d)
    assert _fluidnc_g10(20, offset, machine, tlo, dro + d) == pytest.approx(lower) and lower < offset
    higher = _fluidnc_g10(2, offset, machine, tlo, offset + d)
    assert _fluidnc_g10(20, offset, machine, tlo, dro - d) == pytest.approx(higher) and higher > offset
    shift = {
        "instruction": "Send $#, note the G54 line's Z; G10 L2 P1 Z<that Z − .0100>."
        " Stopped: G10 L20 P1 Z<the DRO Z + .0100> lowers Z0 .010; G10 L20 P1 Z<the DRO Z − .0100> lowers Z0 back."
        " G10 L20 P1 X<the DRO X − t> moves X0 t toward +X; G10 L20 P1 Y<the DRO Y + s>.",
    }
    assert findings(printed(shift, "plan")) == [
        "plan.instruction: $# reads or sets G54 in FluidNC's report units (mm)",
        "plan.instruction: G10 L2 reads or sets G54 in FluidNC's report units (mm)",
        "plan.instruction: G10 L20 P1 Z<the DRO Z − …> lowers Z0: the sign moves the zero the other way",
    ]
    # The standing page names the effect once, and FluidNC agrees with it.
    shop = _process_plans.load_shop()
    rows = {label: text for key in shop["standing"]["notes"] for label, text in shop["notes"][key]["rows"]}
    row = next(text for label, text in rows.items() if label.startswith("Shifting a zero"))
    assert SHIFT.search(row) and SHIFT_EFFECT.search(row)
    # Only the sign: its "Never `$#`" states the rule, it does not use one.
    assert [f for f in findings([("standing", row)]) if "the other way" in f] == []


def test_every_listed_marking_is_in_its_plan() -> None:
    for stem, markings in METRIC_MARKINGS.items():
        directory = _process_plans.plan_path(stem).parent
        text = "".join(p.read_text(encoding="utf-8") for p in [directory / "plan.toml", *directory.glob("diagrams/*.svg")])
        assert [m for m in markings if m not in text] == [], stem


# The feeds prechips prints from the shop's settings (owner 2026-11-30, on the
# fulcrum shaft's "0.1016 mm/rev": lathe feeds print in inches per rev, and
# every turning op says how the lathe gives its speed and feed). The plans'
# text above never carries these: prechips formats them from the setting's
# numbers, so the settings themselves must ask for inches.
LATHE = "pm-1127vf-lb"
MM_UNIT = re.compile(r"\bmm\b")


def test_every_shop_feed_prints_in_inches() -> None:
    shop = _process_plans.load_shop()
    found = []
    for key, setting in shop["settings"].items():
        if "feed_mm_rev" in setting and setting.get("feed_unit") != "in/rev":
            found.append(f"settings.{key}: feed_mm_rev prints mm/rev without feed_unit = \"in/rev\"")
        if "chip_load_mm_per_tooth" in setting and setting.get("feed_unit") != "in/min":
            found.append(f"settings.{key}: chip load prints mm/min without feed_unit = \"in/min\"")
        if MM_UNIT.search(setting.get("feed", "")):
            found.append(f"settings.{key}: feed {setting['feed']!r} is marked mm")
    for key, machine in shop["machines"].items():
        texts = [
            *machine.get("rpm_range_settings", []),
            *(row["setting"] for row in machine.get("feed_chart", [])),
            *(row["setting"] for row in machine.get("thread_chart", [])),
        ]
        found += [f"machines.{key}: {text!r} is marked mm" for text in texts if MM_UNIT.search(text)]
    assert found == []


def _cut_feed_mm_rev(value: object, parameters: dict) -> float | None:
    """A turning cut's screened feed: a number or a ``{{process.key}}`` binding."""
    if isinstance(value, str):
        match = re.fullmatch(r"\{\{process\.(\w+)\}\}", value)
        value = parameters.get(match[1]) if match else None
    return value if isinstance(value, (int, float)) else None


def lathe_feed_findings(plan: dict, shop: dict, power_feeds_in_rev: dict[str, list[float]]) -> list[str]:
    """Each lathe op fed by a per-rev setting either authors its hand feed
    (naming the handwheel) or declares its power feed's motion, which the
    lathe gives (inside its chart plate's feeds for that motion), which the
    op's turning cuts were screened at (turning_deflection), and which the
    machine record's feed_chart says how to set."""
    machine = shop["machines"][LATHE]
    parameters = plan.get("parameters", {})
    found = []
    number = 0
    for setup_index, setup in enumerate(plan.get("setups", []), 1):
        for operation in setup.get("operations", []):
            number += 10
            setting = shop["settings"].get(operation.get("settings"), {})
            motion = operation.get("power_feed")
            where = f"setup {setup_index}, Op {number}"
            if setup.get("machine_ref") != LATHE or "feed_mm_rev" not in setting:
                if motion is not None:
                    found.append(f"{where}: power_feed without a lathe per-rev setting")
                continue
            if "feed" in operation:
                if motion is not None:
                    found.append(f"{where}: power_feed beside an authored feed")
                continue
            if motion not in power_feeds_in_rev:
                found.append(f"{where}: per-rev feed with no power_feed (or an authored hand feed)")
                continue
            if operation.get("cut_kind") == "longitudinal_turning" and motion != "longitudinal":
                found.append(f"{where}: longitudinal turning on the {motion} feed")
            low, high = power_feeds_in_rev[motion]
            feed_in = setting["feed_mm_rev"] / 25.4
            if not low - 1e-9 <= feed_in <= high + 1e-9:
                found.append(f"{where}: {feed_in:.4f} in/rev is outside the lathe's {motion} power feeds")
            for cut in operation.get("turning_cuts", []):
                screened = _cut_feed_mm_rev(cut.get("feed_mm_rev"), parameters)
                if screened is None or screened < setting["feed_mm_rev"] - 1e-9:
                    found.append(f"{where}: cut {cut.get('name')!r} is screened below the printed feed")
            if not any(row["motion"] == motion for row in machine.get("feed_chart", [])):
                found.append(f"{where}: machines.{LATHE} has no {motion} feed_chart row")
    return found


@functools.cache
def _lathe_shop() -> tuple[dict, dict[str, list[float]]]:
    """The prechips shop, and each motion's feeds over every column of the
    lathe's chart plate (shop-equipment feed_plate), in/rev."""
    plate = _shop_equipment.load()["machines"][LATHE]["feed_plate"]
    ranges = {}
    for motion in ("longitudinal", "cross"):
        feeds = [feed for column in plate for feed in column[f"{motion}_in_rev"].values()]
        ranges[motion] = [min(feeds), max(feeds)]
    return _process_plans.load_shop(), ranges


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_lathe_power_feed_prints_its_gearbox_setting(stem: str) -> None:
    shop, power_feeds = _lathe_shop()
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    assert lathe_feed_findings(plan, shop, power_feeds) == []


def test_the_lathe_feed_chart_is_the_plates_column_1() -> None:
    """common.toml's feed_chart is the chart plate's feed column 1, the shop's
    one change-gear set for power feeds: its gears and, knob by knob, its
    feeds (the shop-equipment record's feed_plate[0])."""
    shop, _ = _lathe_shop()
    column = _shop_equipment.load()["machines"][LATHE]["feed_plate"][0]
    expected = sorted(
        (motion, round(feed * 25.4, 6), f"change gears {column['gears']}; feed rate knob {knob}; feed/thread knob at feed")
        for motion in ("longitudinal", "cross")
        for knob, feed in column[f"{motion}_in_rev"].items()
    )
    rows = shop["machines"][LATHE]["feed_chart"]
    assert sorted((row["motion"], round(row["feed_mm_rev"], 6), row["setting"]) for row in rows) == expected


def test_lathe_feed_findings_are_caught() -> None:
    shop = {
        "machines": {LATHE: {"feed_chart": [{"motion": "longitudinal", "feed_mm_rev": 0.0635, "setting": "gears 1, knob C"}]}},
        "settings": {"ar": {"feed_mm_rev": 0.1016}, "fine": {"feed_mm_rev": 0.0254}, "coarse": {"feed_mm_rev": 0.2032}},
    }
    power_feeds = {"longitudinal": [0.0025, 0.012], "cross": [0.0015, 0.0056]}
    ops = [
        {"settings": "ar"},
        {"settings": "ar", "feed": "carriage handwheel", "power_feed": "cross"},
        {"settings": "fine", "power_feed": "longitudinal"},
        {"settings": "ar", "cut_kind": "longitudinal_turning", "power_feed": "cross"},
        {"settings": "ar", "power_feed": "longitudinal"},
        {"settings": "fine", "feed": "carriage handwheel, about .001 in/rev"},
        {"settings": "coarse", "power_feed": "longitudinal"},
        {"settings": "ar", "power_feed": "longitudinal", "turning_cuts": [{"name": "rough", "feed_mm_rev": "{{process.turn_feed_mm_rev}}"}]},
    ]
    plan = {"parameters": {"turn_feed_mm_rev": 0.0508}, "setups": [{"machine_ref": LATHE, "operations": ops}]}
    assert lathe_feed_findings(plan, shop, power_feeds) == [
        "setup 1, Op 10: per-rev feed with no power_feed (or an authored hand feed)",
        "setup 1, Op 20: power_feed beside an authored feed",
        "setup 1, Op 30: 0.0010 in/rev is outside the lathe's longitudinal power feeds",
        "setup 1, Op 40: longitudinal turning on the cross feed",
        "setup 1, Op 40: machines.pm-1127vf-lb has no cross feed_chart row",
        "setup 1, Op 80: cut 'rough' is screened below the printed feed",
    ]
    coarse = {"setups": [{"machine_ref": LATHE, "operations": [{"settings": "coarse", "power_feed": "cross"}]}]}
    shop["machines"][LATHE]["feed_chart"].append({"motion": "cross", "feed_mm_rev": 0.0762, "setting": "gears 1, knob B"})
    assert lathe_feed_findings(coarse, shop, power_feeds) == ["setup 1, Op 10: 0.0080 in/rev is outside the lathe's cross power feeds"]

"""The pen hanger's CAM recipe agrees with its model and plan."""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "pn_pen_hanger"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "hanger.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    sections = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for name, groups in RECIPE.PROGRAMS:
        text = [
            f"({name})",
            f"({ctx['comment']})",
            "(Begin preamble)",
            "G17 G90",
            "G20",
            "G54",
        ]
        keys = [group[0] if isinstance(group, tuple) else group for group in groups]
        for index, key in enumerate(keys):
            job = sections[key]
            number = ctx["numbers"][job["tool"]]
            if index or name in RECIPE.LOAD_FIRST_TOOL:
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                    f"M6 T{number}",
                ]
            text += [
                f"M3 S{job['rpm']:g}",
                *(
                    line.format(
                        feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}"
                    )
                    for line in lines_of[key]
                ),
            ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text(
            "\n".join(map(_gcode.to_inches, _gcode.resume_after_tool_changes(text))) + "\n", encoding="utf-8"
        )


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _lines(ctx: dict, key: str) -> list[str]:
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def _expect(ctx: dict, program: str, check: str) -> dict:
    return next(kw for p, c, kw in ctx["expect"] if p == program and c == check)


def test_context_numbers_the_tools_and_places_the_cuts(ctx) -> None:
    assert ctx["numbers"] == {"spot": 1, "drill-29": 2, "drill-1-16": 3, "em-eighth": 4}
    spot = _expect(ctx, "pn-pen-hanger-01-strap@0", "holes")
    drill = _expect(ctx, "pn-pen-hanger-01-strap@1", "holes")
    pin_drill = _expect(ctx, "pn-pen-hanger-01-strap@2", "holes")
    assert drill["centres"] == [[13.0, -24.117], [13.0, -13.957]]
    assert pin_drill["centres"] == [[11.175, -19.037], [15.493, -19.037]]
    assert spot["centres"] == [*drill["centres"], *pin_drill["centres"]]
    assert drill["z_bottom"] == -1.538
    assert pin_drill["z_bottom"] == -0.977
    assert spot["z_bottom"] == 1.684
    strap = _expect(ctx, "pn-pen-hanger-01-strap@3", "outline")
    assert len(strap["tabs"]) == 14
    assert {(t["top"], t["floor"], t["thickness"]) for t in strap["tabs"]} == {
        (1.27, 0.0, 1.27)
    }
    assert strap["passes"][0]["levels"] == [2.375, 1.499, 0.622, -0.254]
    slots = _lines(ctx, "slots")
    assert slots.count("G1 Z-10.668 F{feed}") == 1
    assert sum(line.startswith("G1 Z") for line in slots) == 46
    assert {line.split()[2] for line in slots if line.startswith("G1 X")} == {
        "Y-7.061",
        "Y-5.131",
    }


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"blank_length_in": 6.9, "blank_length_min_mm": 175.26}, "right end strip"),
        ({"top_waste_mm": 7.0}, "left end strip"),
        ({"bar_edge_offset_mm": 15.0}, "bar_edge_offset_mm"),
        ({"spoil_plate_width_mm": 40.0}, "narrower than the bar"),
        ({"spoil_plate_length_mm": 152.4}, "stops short of the blank's right end"),
        ({"jaw_top_mm": 7.0}, "jaw_top_mm"),
        ({"spot_dia_mm": 1.7}, "under the 1/16 pin pilot drill"),
        ({"tab_station_7_mm": 168.0}, "corners at the strap's ends"),
        ({"tab_station_4_mm": 100.0}, "tab_pitch_max_mm"),
        ({"plate_gap_mm": 36.0}, "plate_gap_mm"),
        ({"slot_offset_mm": 1.1, "slot_width_mm": 5.375}, "inside its band"),
        ({"slot_levels": 20, "slot_level_mm": 0.5334}, "slot_level_max_mm"),
        ({"slot_projection_min_mm": 13.0}, "collet reaches the packing block"),
        ({"packing_support_mm": 28.575, "packing_top_mm": 0.762}, "clear the thickest strap"),
        ({"packing_block_mm": 19.05}, "packing_top_mm"),
        ({"em_feed_per_min_mm": 250.0}, "em_feed_per_min_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(changes, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(changes)
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        (
            "strap_outline",
            lambda line: line == "G1 Z1.270 F{feed}",
            lambda line: "G1 Z0.622 F{feed}",
            "outline",
        ),
        (
            "strap_drill",
            lambda line: line == "G1 Z-1.538 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        (
            "slots",
            lambda line: line == "G1 X46.013 Y-5.131 F{feed}",
            lambda line: "G1 X46.013 Y-4.831 F{feed}",
            "keep_out",
        ),
        (
            "slots",
            lambda line: line == "G1 Z-10.668 F{feed}",
            lambda line: "G1 Z-10.300 F{feed}",
            "cleared",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def test_setup_6_grips_packing_blocks_as_fixture_and_matches_upright_beam() -> None:
    """Setup 6 jaws grip the twin packing 1-2-3 blocks on 1-3/16 in parallels,
    not the U-guide directly; its upright beam clamp spans the jaw-backed band
    above bond_seat_mm (#4280)."""
    p = PLAN["parameters"]
    setup6 = PLAN["setups"][5]
    hold = setup6["vise_hold"]
    beam = setup6["beam"]
    plates = FEATURES["features"]["guide_plates"]

    assert hold["grips"] == "fixture"
    assert hold["part_height_mm"] == "{{process.packing_block_mm}}"
    assert hold["parallel_height_mm"] == "{{process.packing_support_mm}}"
    assert hold["along_jaws_mm"] == "{{process.packing_length_mm}}"
    assert hold["across_jaws_mm"] == pytest.approx(
        2 * p["packing_width_mm"] + plates["width_nominal"]
    )

    assert beam["axis"] == "z"
    assert "vise_left" not in beam
    expected_low = p["packing_support_mm"] - p["bond_seat_mm"]
    expected_high = p["vise_jaw_height_mm"] - p["bond_seat_mm"]
    assert beam["clamp_mm"] == pytest.approx([expected_low, expected_high])
    assert plates["reach_nominal"] - beam["clamp_mm"][1] == pytest.approx(
        -p["slot_jaw_top_mm"]
    )

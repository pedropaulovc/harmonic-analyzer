"""The latch hook's CAM recipe agrees with its model and plan.

``cad/process/pd_latch_hook/cam.py`` writes its three files' paths itself
(the flat hook and the trial strip from the sheet, the former's two die
halves from one length of 1/2 in bar, the base's two holes); its ``context``
runs here on the drawing's requirement manifest with no FreeCAD and no
SolidWorks, and refuses any plan number that disagrees with the model, the
shop or the holding. The posted programs are stood in for by the recipe's
own lines under the grbl post's tool-change block, so every check the recipe
declares runs on them, and seeded faults show each check catches what it
guards.
"""

from __future__ import annotations

import copy
import re
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "pd_latch_hook"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
P = PLAN["parameters"]
F = FEATURES["features"]


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "hook.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min."""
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
        for key in groups:
            job = sections[key]
            number = ctx["numbers"][job["tool"]]
            text += [
                "M5",
                f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                f"M6 T{number}",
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
            "\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8"
        )


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _outline(ctx: dict, program: str) -> dict:
    return next(
        kwargs
        for name, check, kwargs in ctx["expect"]
        if name == program and check == "outline"
    )


def test_context_accepts_the_plan_and_cuts_every_piece(context) -> None:
    assert context["numbers"] == {"em-sixteenth": 1, "em-quarter": 2, "drill-30": 3}
    names = [name for name, _ops in RECIPE.PROGRAMS]
    assert names == [
        "pd-latch-hook-01-sheet",
        "pd-latch-hook-02-former",
        "pd-latch-hook-03-holes",
    ]
    assert RECIPE.LOAD_FIRST_TOOL == tuple(names)
    sheet = {
        e["name"].split(" ")[0] for e in _outline(context, names[0])["elements"]
    }
    assert sheet == {"hook", "trial"}
    former = {
        e["name"].split(" ")[0] for e in _outline(context, names[1])["elements"]
    }
    assert former == {"outer", "inner"}
    assert len(context["holes"]) == 2
    # Every level is the same depth; the last stands the plan's tip height.
    levels = context["levels"]
    assert len(levels["sheet"]) == P["sheet_level_count"]
    assert len(levels["former"]) == P["die_level_count"]
    assert levels["sheet"][-1] == pytest.approx(P["sheet_tip_z_mm"], abs=1e-3)
    assert levels["former"][-1] == pytest.approx(P["die_tip_z_mm"], abs=1e-3)
    # The 1/16 end mill fits the title block's inside corners.
    r = _outline(context, names[0])["passes"][0]["offset"]
    assert r <= P["inside_corner_max_mm"]


def test_the_former_presses_the_drawing_at_its_design_point() -> None:
    # The design yield sits inside the window of yields at which the die
    # presses every printed formed value; the first caliper reading's band
    # spans that window and holds the design point's reading.
    assert (
        P["window_yield_min_mpa"]
        < P["former_design_yield_mpa"]
        < P["window_yield_max_mpa"]
    )
    assert P["strip_yield_min_mpa"] <= P["window_yield_min_mpa"]
    assert P["window_yield_max_mpa"] <= P["strip_yield_max_mpa"]
    assert (
        P["check_tip_x_min_mm"] <= P["relation_tip_x_yd_mm"] <= P["check_tip_x_max_mm"]
    )
    # Softer strip springs back less: the tab's far point stands further out.
    assert (
        P["relation_tip_x_yhi_mm"]
        < P["relation_tip_x_yd_mm"]
        < P["relation_tip_x_ylo_mm"]
    )
    # The dies are bent tighter than the drawing: the strip springs open.
    assert P["roll_die_radius_mm"] < F["roll"]["radius_nominal"]
    assert P["roll_die_deg"] > F["roll"]["angle"]
    assert P["tab_die_radius_mm"] < F["tab"]["radius_nominal"]
    # The trial strip's length reading is the hook's less the ear's width.
    width = F["side_edge"]["width_nominal"]
    assert P["check_trial_length_min_mm"] == pytest.approx(
        P["check_overall_min_mm"] - width, abs=1e-3
    )
    assert P["check_trial_length_max_mm"] == pytest.approx(
        P["check_overall_max_mm"] - width, abs=1e-3
    )


def test_every_yield_and_thickness_corner_keeps_the_tab_in_its_band() -> None:
    lo, hi = F["tab"]["radius"]
    assert lo <= P["corner_tab_r_min_mm"] <= P["corner_tab_r_max_mm"] <= hi
    lo, hi = F["ear_bend"]["radius"]
    assert lo <= P["ear_formed_radius_min_mm"] <= P["ear_formed_radius_max_mm"] <= hi


def test_the_die_blank_holds_both_halves_and_their_channel() -> None:
    # The channel takes one slot and at most two passes, with the place error
    # on each side.
    least = P["die_cutter_dia_mm"] + 2 * P["die_place_error_mm"]
    assert least <= P["die_gap_min_mm"] <= P["die_gap_max_mm"] <= 2 * least
    assert P["die_least_width_mm"] >= P["die_body_min_mm"]
    # Each half's tape holds the cutter's lift over its narrowest body.
    for key in ("outer_die_bond_area_mm2", "inner_die_bond_area_mm2"):
        assert P[key] >= P["die_least_width_mm"] ** 2
    assert P["die_y_span_mm"] <= P["plate_width_mm"] + P["die_blank_back_y_mm"]


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("blank_length_mm", 100.0, "blank_length_mm"),
        ("blank_front_margin_mm", 10.0, "blank_front_margin_mm"),
        ("hook_bond_area_mm2", 1000.0, "hook_bond_area_mm2"),
        ("trial_bond_area_mm2", 900.0, "trial_bond_area_mm2"),
        ("tape_stack_mm", 0.4, "tape stack is outside its band"),
        ("sheet_tip_z_mm", 0.1, "sheet_tip_into_plate_mm"),
        ("sheet_cutter_dia_mm", 0.7874, "1/16 end mill's diameter"),
        ("jaw_top_over_plate_mm", 6.0, "jaw_top_over_plate_mm"),
        ("em_sixteenth_projection_min_mm", 5.0, "collet would not clear"),
        ("part_gap_mm", 0.5, "part_gap_mm"),
        ("former_design_yield_mpa", 280.0, "former_design_yield_mpa"),
        ("strip_yield_max_mpa", 320.0, "former_design_yield_mpa"),
        ("roll_die_radius_mm", 40.0, "roll_die_radius_mm"),
        ("window_yield_min_mpa", 300.0, "window_yield_min_mpa"),
        ("check_tip_x_min_mm", 29.0, "check_tip_x_min_mm"),
        ("check_overall_max_mm", 98.0, "check_overall_max_mm"),
        ("ear_press_deg", 90.0, "ear_press_deg"),
        # The inner half moved: its least body behind the face changes.
        ("die_shift_mm", 3.0, "die_least_width_mm"),
        ("die_gap_min_mm", 7.0, "die_gap_min_mm"),
        ("die_least_width_mm", 30.0, "die_least_width_mm"),
        ("die_body_min_mm", 40.0, "least body"),
        ("outer_die_bond_area_mm2", 6000.0, "outer_die_bond_area_mm2"),
        ("die_level_count", 4, "die_level_count"),
        ("former_feed_mm_min", 500.0, "former_feed_mm_min"),
        ("em_quarter_projection_min_mm", 10.0, "collet would not clear"),
        ("drill_30_dia_mm", 3.3, "is not the #30's"),
        ("drill_30_projection_min_mm", 80.0, "longer than the drill"),
        ("spoil_drill_max_mm", 0.5, "deeper into the plate"),
        ("holes_bond_area_mm2", 100.0, "holes_bond_area_mm2"),
        ("holes_tip_z_mm", -1.5, "holes_tip_z_mm"),
        # The work stop's rod: its top too near the deepest cut, or its end
        # off the plate's end.
        ("stop_rod_top_under_plate_min_mm", 1.0, "stop rod"),
        ("stop_rod_top_under_plate_max_mm", 4.0, "stop rod"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_an_upcut_sheet_end_mill_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    tool = next(t for t in plan["tools"] if t["id"] == "em-sixteenth")
    del tool["axial_direction"]
    with pytest.raises(ValueError, match="downcut"):
        _context(plan)


def test_the_old_layout_with_the_cutter_inside_the_jaw_clearance_floor_is_refused() -> None:
    # The .100 layout before rule T-grip: the 1/16 in end mill's edge passed
    # 0.965 mm off the fixed jaw's face, under cnc.jaw-clearance's 1.0 mm.
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(
        part_margin_y_mm=2.54, hook_base_end_y_mm=-2.54, blank_front_margin_mm=17.662
    )
    with pytest.raises(ValueError, match="jaw-clearance floor"):
        _context(plan)


def _seed(ctx: dict, label: str, pick, change) -> dict:
    """``ctx`` with the first line of job ``label`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    job = next(j for j in seeded["jobs"] if j["label"] == label)
    lines = job["ops"][0][2]
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


def _swap(old: str, new: str):
    return (lambda line: line.startswith(old)), (lambda line: line.replace(old, new, 1))


@pytest.mark.parametrize(
    ("label", "pick_change", "check"),
    [
        # The hook's arm edge cut .3 mm off its path.
        ("sheet", _swap("G1 X31.074 Y-22.699", "G1 X31.074 Y-22.399"), "outline"),
        # The sheet's last level taken deeper into the spoil plate.
        ("sheet", _swap("G1 Z-0.102", "G1 Z-0.400"), "depth"),
        # A die face cut .3 mm off its path.
        ("former", _swap("G1 X62.218 Y-54.514", "G1 X62.218 Y-54.214"), "outline"),
        # The former's last level taken deeper into the spoil plate.
        ("former", _swap("G1 Z-0.102", "G1 Z-0.400"), "depth"),
        # The channel's opening slot rapided through the blank.
        (
            "former",
            _swap("G1 X149.400 Y-66.220 F{feed}", "G0 X149.400 Y-66.220"),
            "rapid",
        ),
        # The near hole drilled .3 mm off its station.
        ("holes", _swap("G0 X-5.639 Y4.039", "G0 X-5.339 Y4.039"), "holes"),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    context, tmp_path, label, pick_change, check
) -> None:
    seeded = _seed(context, label, *pick_change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def test_the_plate_takes_its_zeros_once_and_goes_back_against_the_work_stop() -> None:
    # Owner 2026-12-12: a zero is taken again only where its face moved;
    # owner 2026-11-24: the work stop holds X0. The sheet's setup takes the
    # plate's zeros, then sets the rod; the former's takes no touch-off (the
    # plate goes back against the rod, on the same parallels); the holes'
    # takes X0 and Y0 on the hand-placed hook only, Z0 standing.
    touch = re.compile(r"3D probe|Zero tab|Z zero")
    setups = {s["id"]: s["operations"] for s in PLAN["setups"]}

    def touches(ops: list[dict]) -> list[int]:
        return [
            i
            for i, op in enumerate(ops)
            if touch.search(
                op.get("instruction", "")
                + op.get("instruction_detailed", "")
                + "".join(s["text"] for s in op.get("steps", ()))
            )
        ]

    sheet = setups["cnc-mill-bond-blank"]
    (stop,) = [i for i, op in enumerate(sheet) if op.get("tool") == "work-stop"]
    assert touches(sheet) and max(touches(sheet)) < stop
    assert not touches(setups["cnc-mill-bond-die"])
    holes = setups["cnc-mill-bond-hooks"]
    assert touches(holes)
    assert not any("Z zero" in op.get("instruction_detailed", "") for op in holes)

    # The rod is a keep-out of the two files cut while it stands, not of the
    # holes, cut after it comes off.
    rods = {
        program
        for program, check, kwargs in _context()["expect"]
        if check == "keep_out"
        and any(box["name"] == "work stop rod" for box in kwargs["boxes"])
    }
    assert rods == {RECIPE.PROGRAMS[0][0], RECIPE.PROGRAMS[1][0]}


def test_a_work_stop_rod_set_too_high_meets_the_former_run_outs(context, tmp_path) -> None:
    # The former's passes run out past X0 over the rod at every level; the
    # sheet's never leave the plate. A rod whose top stands only .040 under
    # the plate top lies within the clearance under the last level.
    high = copy.deepcopy(context)
    for _program, check, kwargs in high["expect"]:
        if check == "keep_out":
            for box in kwargs["boxes"]:
                if box["name"] == "work stop rod":
                    box["z_top"] = -1.016 + P["stop_clear_min_mm"]
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {f"{RECIPE.PROGRAMS[1][0]}.nc"}

"""The stop block's CAM recipe agrees with its model and plan.

``cad/process/ms_stop_block/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features the
``drilled_block`` adapter binds) with no FreeCAD and no SolidWorks, and
refuses any plan number that disagrees with the model, the shop or the
holding. The posted programs are stood in for by the recipe's own section
lines under the grbl post's tool-change block, so every check the recipe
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

STEM = "ms_stop_block"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "stop.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min; a tap stop's lines after its M6, ending with its M30."""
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
        for key in keys:
            if key in ctx["manual"]:
                manual = ctx["manual"][key]
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{manual['tool']} {manual['label']}, {manual['setting']}",
                    f"M6 T{manual['tool']}",
                    *manual["gcode"],
                ]
                continue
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
        if not any(key in ctx["manual"] for key in keys):
            text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_numbers_the_tools(context) -> None:
    assert context["numbers"] == {
        "em-half": 1,
        "em-eighth": 2,
        "chamfer": 3,
        "spot": 4,
        "drill-43": 5,
        "tap-guide": 6,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)
    assert not any(name.endswith("-relief") for name, _ops in RECIPE.PROGRAMS)
    # The thumb hole is tapped where ms-stop-block-10-thumb drilled it.
    drilled = next(
        kwargs["centres"]
        for program, check, kwargs in context["expect"]
        if program == "ms-stop-block-10-thumb@1" and check == "holes"
    )
    assert drilled == [context["manual"]["tap_thumb"]["at"]]
    for stop in context["manual"].values():
        assert stop["tool"] == 6
        assert stop["gcode"][0] == "G53 G0 Z0.000" and stop["gcode"][-1] == "M30"


def test_rebate_corner_radius_max_is_validated_from_feature_manifest() -> None:
    bad = copy.deepcopy(FEATURES)
    bad["features"]["rebate_corner"]["corner_radius_max_design"] = 0.20
    with pytest.raises(ValueError, match="corner_radius_max_design"):
        RECIPE.context(bad, PLAN, SHOP, "stop.step")


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("end_trim_mm", 6.0, "end_trim_mm"),
        ("bar_after_skim_mm", 32.0, "bar_after_skim_mm"),
        ("vise_rod_dia_mm", 6.35, "vise_rod_dia_mm"),
        ("thickness_min_mm", 13.0, "thickness_min_mm"),
        ("rebate_centre_x_mm", 4.5, "rebate_centre_x_mm"),
        ("rebate_back_height_mm", 2.0, "rebate_back_height_mm"),
        ("slot_cut_max_mm", 3.175, "slot_cut_max_mm"),
        ("slot_nogo_pin_in", 0.131, "slot_nogo_pin_in"),
        ("slot_test_feed_per_min_mm", 213.36, "slot_test_feed_per_min_mm"),
        ("slot_test_x_mm", 13.0, "inside the waste end"),
        ("test_far_y_mm", 29.0, "test_far_y_mm"),
        ("chamfer_tip_depth_mm", 1.9, "chamfer_tip_depth_mm"),
        ("thumb_tip_height_mm", 5.5, "thumb_tip_height_mm"),
        ("thumb_tap_reach_mm", 13.0, "thumb_tap_reach_mm"),
        ("thumb_tap_roof_clear_mm", 0.1, "under the roof"),
        ("thumb_tap_roof_clear_mm", 4.0, "does not pass the rebate floor"),
        ("plate_tap_reach_mm", 8.0, "between the thread"),
        ("spot_dia_mm", 3.0, "under the #43"),
        ("lying_grip_mm", 8.0, "lying_grip_mm"),
        ("back_grip_mm", 6.8453, "back_grip_mm"),
        ("edge_grip_mm", 10.0203, "edge_grip_mm"),
        ("height_grip_mm", 6.8453, "height_grip_mm"),
        ("end_grip_mm", 19.5453, "end_grip_mm"),
        ("far_grip_mm", 19.5453, "far_grip_mm"),
        ("tap_stack_max_mm", 300.0, "tap_stack_max_mm"),
        # The work stop's rod would sit on Setup 7's taller parallels.
        ("stop_rod_top_min_mm", 28.0, "stop rod"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _lines(ctx: dict, key: str) -> list[str]:
    if key in ctx["manual"]:
        return ctx["manual"][key]["gcode"]
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``key`` (or of a tap stop)
    that ``pick`` accepts replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # The first back-face pass moved onto the slice's middle: a full-width slot.
        (
            "back_face",
            lambda line: line.startswith("G0 X") and " Y" in line,
            lambda line: line.split(" Y")[0] + " Y-9.525",
            "face",
        ),
        # The first rebate wall pass run into the roof.
        (
            "rebate",
            lambda line: line.startswith("G1 X"),
            lambda line: "G1 X2.000 F{feed}",
            "keep_out",
        ),
        # The thumb hole drilled short of the rebate.
        (
            "thumb_drill",
            lambda line: line == "G1 Z4.510 F{feed}",
            lambda line: "G1 Z6.000 F{feed}",
            "holes",
        ),
        # A peck re-entry rapided past the depth already drilled.
        (
            "thumb_drill",
            lambda line: line == "G0 Z12.692",
            lambda line: "G0 Z10.000",
            "rapid",
        ),
        # A tap stop that holds (M0) instead of ending Idle.
        (
            "tap_thumb",
            lambda line: line == "M30",
            lambda line: "M0",
            "tap_stop",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    context, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(context, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def test_squaring_sequence_uses_vise_rod_before_flat_parallel_clamping(context) -> None:
    """Every rod-clamped setup puts a machined face against the fixed jaw."""
    by_title = {s["title"]: s for s in PLAN["setups"]}
    titles = [s["title"] for s in PLAN["setups"]]
    assert titles.index("Back face skim") < titles.index("Locating edge skim")
    assert titles.index("Locating edge skim") < titles.index("Mating face to the depth")
    assert titles.index("Mating face to the depth") < titles.index("Top face to the height")
    assert titles.index("Top face to the height") < titles.index("Locating end skim")
    assert titles.index("Locating end skim") < titles.index("Rebate")

    for title, prog, moving_face in (
        ("Locating edge skim", "ms-stop-block-02-edge", "sawn"),
        ("Mating face to the depth", "ms-stop-block-03-mating", "as_bought"),
        ("Rebate", "ms-stop-block-06-rebate", "as_bought"),
    ):
        hold = by_title[title]["vise_hold"]
        assert hold["fixed_jaw_face"] == "machined", title
        assert hold["moving_jaw_face"] == moving_face, title
        assert hold["moving_jaw_contact"] == "rod", title
        boxes = next(
            kwargs["boxes"]
            for p, check, kwargs in context["expect"]
            if p == prog and check == "keep_out"
        )
        assert any(box["name"] == "vise rod" for box in boxes), prog

    # Locating end skim squares TOP to the fixed jaw's top before Rebate grips end L.
    end_skim = by_title["Locating end skim"]
    assert end_skim["vise_hold"]["fixed_jaw_face"] == "machined"
    assert end_skim["vise_hold"]["moving_jaw_face"] == "machined"
    assert end_skim["vise_hold"]["moving_jaw_contact"] == "flat"
    assert any(op.get("tool") == "square" for op in end_skim["operations"])

    # Every rod setup diagram draws the vise rod with class="part-rest".
    diagrams = _process_plans.plan_path(STEM).parent / "diagrams"
    for svg_name in ("edge.svg", "mating.svg", "rebate.svg"):
        text = (diagrams / svg_name).read_text(encoding="utf-8")
        assert 'class="part-rest"' in text, svg_name


def _setup(setup_id: str) -> dict:
    return next(s for s in PLAN["setups"] if s["id"] == setup_id)


def _parallels_in(setup_id: str) -> float:
    key = _setup(setup_id)["vise_hold"]["parallel_height_mm"]
    return PLAN["parameters"][key.strip("{}").removeprefix("process.")]


def test_a_parallel_change_writes_z0_by_the_nominal_step() -> None:
    # Owner 2026-12-19: Z0 moves between parallel sizes by a G10 of the
    # nominal height difference, no touch; G10 Z<the DRO Z + d> lowers it d.
    step = re.compile(r"G10 L20 P1 Z<the DRO Z ([+−]) (\.\d{4})[ >]")
    for setup_id, before, op_id in (
        ("top-face-height", "mating-face-depth", "probe-top-face"),
        ("locating-end-skim", "top-face-height", "square-top"),
        ("far-end-length", "locating-end-roof-chamfer", "probe-far-end"),
        ("far-ends-roof-chamfer", "far-end-length", "probe-far-chamfer"),
    ):
        op = next(o for o in _setup(setup_id)["operations"] if o["id"] == op_id)
        text = op["instruction"] + op.get("instruction_detailed", "")
        assert "Z zero" not in text, setup_id
        sign, amount = step.search(text).groups()
        lowered = float(amount) * (1 if sign == "+" else -1)
        drop = (_parallels_in(before) - _parallels_in(setup_id)) / 25.4
        assert lowered == pytest.approx(drop, abs=5e-5), setup_id


def test_the_work_stop_holds_x0_on_top_from_setup_6_to_setup_9(context) -> None:
    # Owner 2026-11-24: the work stop holds X0. Setup 6 takes X0 on TOP,
    # then sets the rod; Setups 7-9 take no X touch, TOP pushed on the rod.
    touch_x = re.compile(r"Zero tab X|X0 [^.;]*3D probe|3D probe X0")
    ops = _setup("locating-end-skim")["operations"]
    ids = [o["id"] for o in ops]
    stop = next(i for i, o in enumerate(ops) if o.get("tool") == "work-stop")
    touch = next(
        i for i, o in enumerate(ops)
        if touch_x.search(o["instruction"] + o.get("instruction_detailed", ""))
    )
    assert touch < stop < ids.index("skim-end-l")
    for setup_id in ("rebate", "locating-end-roof-chamfer", "far-end-length"):
        setup = _setup(setup_id)
        assert "work-stop" in setup["uses"], setup_id
        assert "X0 stands on the work stop" in setup["datum"], setup_id
        assert setup["zero"]["x"] == "the TOP face (left)", setup_id
        for op in setup["operations"]:
            assert not touch_x.search(
                op.get("instruction", "") + op.get("instruction_detailed", "")
            ), (setup_id, op["id"])

    # Files 05-08 keep out of the rod, left of X0; no other file meets it.
    rods: dict[str, list[dict]] = {}
    for program, check, kwargs in context["expect"]:
        if check == "keep_out":
            rods.setdefault(program.partition("@")[0], []).extend(
                box for box in kwargs["boxes"] if box["name"] == "work stop rod"
            )
    held = {
        "ms-stop-block-05-end-skim",
        "ms-stop-block-06-rebate",
        "ms-stop-block-07-locating-end",
        "ms-stop-block-08-far-end",
    }
    assert {name for name, boxes in rods.items() if boxes} == held
    assert all(box["x"][1] == 0.0 for name in held for box in rods[name])


def test_a_work_stop_rod_set_too_high_meets_the_far_end_facing(tmp_path) -> None:
    # The far end's last level, .840 over its 1-1/8 in parallels, is the
    # lowest cut over the rod: a rod top over the plan's band lies under it.
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_rod_top_max_mm"] = 29.6
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {"ms-stop-block-08-far-end.nc"}

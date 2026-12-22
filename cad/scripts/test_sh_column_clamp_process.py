"""The column clamp pair's family plan and its one CAM recipe agree with
both halves' models.

``cad/process/sh_column_clamp/plan.toml`` is one prechips family plan for
MHA-SH-01 (front) and MHA-SH-02 (back) and ``cam.py`` beside it posts every
program of the pair once (owner rulings 2026-11-24): neither half has a plan
or a recipe of its own. The recipe writes every path itself; its ``context``
runs here on both drawings' requirement manifests (the features the
``clamp_half`` adapter binds) with no FreeCAD and no SolidWorks, and refuses
any plan number that disagrees with a model, the shop or the holding, and
any difference between the two halves' shared CC programs. The posted programs
are stood in for by the recipe's own section lines under the grbl post's
tool-change block, so every check the recipe declares runs on them, and seeded
faults show each check catches what it guards.
"""

from __future__ import annotations

import copy
import os
import re
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features

STEM = "sh_column_clamp"
PARTS = {"front": "sh_column_clamp_front", "back": "sh_column_clamp_back"}
SHOP = _process_plans.load_shop()
PLAN_TEXT = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
PLAN = tomllib.loads(PLAN_TEXT)
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = {
    half: export_features.requirement_manifest(part) for half, part in PARTS.items()
}
STEPS = {half: f"{half}.step" for half in PARTS}
PROGRAMS = tuple(name for name, _ops in RECIPE.PROGRAMS)


def _views(plan: dict | None = None) -> dict:
    return {half: _process_plans.part_view(plan or PLAN, half) for half in PARTS}


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, _views(plan), SHOP, STEPS)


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
        (out / f"{name}.nc").write_text(
            "\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n",
            encoding="utf-8",
        )


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_the_family_is_the_enrolled_plan_and_recipe_of_both_halves() -> None:
    assert _process_plans.family_parts(STEM) == PARTS
    assert _process_plans.part_stems(STEM) == tuple(PARTS.values())
    assert STEM in _process_plans.TRAVELER_STEMS and STEM in _cam_programs.CAM_STEMS
    for part in PARTS.values():
        # No plan, recipe, task or nc/ directory under a half's own name.
        assert part not in _process_plans.TRAVELER_STEMS
        assert part not in _cam_programs.CAM_STEMS
        # (A leftover __pycache__ from an older checkout is not a plan.)
        for name in ("plan.toml", "cam.py"):
            assert not (_process_plans.PROCESS_ROOT / part / name).exists()
    # The shared sheet once, then a placeholder under each half's own name.
    assert [path.name for path in _process_plans.traveler_pdf_paths(STEM)] == [
        "sh-column-clamp-traveler.pdf",
        "sh-column-clamp-front-traveler.pdf",
        "sh-column-clamp-back-traveler.pdf",
    ]
    inputs = _cam_programs.cam_inputs(STEM)
    assert {name for name in inputs if "/sh_" in name} == {
        f"{kind}/{part}" for kind in ("features", "step") for part in PARTS.values()
    }


def test_one_tool_number_means_one_tool_in_every_file(context) -> None:
    assert context["numbers"] == {
        "em-half": 1,
        "spot": 2,
        "drill-9": 3,
        "drill-29": 4,
        "tap-guide": 5,
    }
    assert context["numbers"] == {
        tool["id"]: tool["number"] for tool in PLAN["tools"] if "number" in tool
    }
    assert RECIPE.LOAD_FIRST_TOOL == PROGRAMS
    # Every file's M6 calls are checked against those numbers.
    called = {
        program: kwargs["tools"]
        for program, check, kwargs in context["expect"]
        if check == "tool_changes"
    }
    # Owner 2026-12-16: one tool per file from the outside faces on, so a
    # setup runs each tool's file on all its halves before the next tool
    # goes in. Within every setup no tool comes back after another.
    called |= {
        program: [kwargs["tool"]]
        for program, check, kwargs in context["expect"]
        if check == "tap_stop"
    }
    assert set(called) == set(PROGRAMS)
    assert all(len(tools) == 1 for tools in called.values())
    for setup in PLAN["setups"]:
        order = [called[name][0] for name in setup.get("programs", ())]
        loads = [tool for k, tool in enumerate(order) if not k or order[k - 1] != tool]
        assert len(loads) == len(set(loads)), (setup["title"], order)
    assert [called[name][0] for name in PROGRAMS[5:12]] == [1, 2, 4, 5, 5, 2, 3]
    for stop in context["manual"].values():
        assert stop["tool"] == 5
        assert stop["gcode"][0] == "G53 G0 Z0.000" and stop["gcode"][-1] == "M30"
    # The sheet says the same numbers wherever it names an M6.
    setups = PLAN_TEXT[PLAN_TEXT.index("[[setups]]") :]
    assert set(re.findall(r"M6 T(\d)", setups)) == {"1", "2", "3", "4", "5"}
    for number, tool in (("3", "#9 drill"), ("4", "#29 drill"), ("5", "the tap guide")):
        assert all(
            tool in sentence for sentence in re.findall(rf"M6 T{number}[^.]*\.", setups)
        )


def test_both_halves_holes_come_from_one_zero_at_the_near_side(context) -> None:
    # The front's from its right end (-X), the back's from its left (+X), at
    # the same stations.
    front_holes = next(
        kwargs["centres"]
        for program, check, kwargs in context["expect"]
        if program == "sh-column-clamp-front-11-spot" and check == "holes"
    )
    back_holes = [context["manual"][key]["at"] for key in ("back.tap_1", "back.tap_2")]
    assert [[-x, y] for x, y in front_holes] == back_holes


def test_the_shared_programs_are_posted_once_and_cut_every_blank_alike(context) -> None:
    # Owner ruling 2026-12-18: the back grows to the front's .685, so the
    # outside face is cut alike on all six too.
    assert PROGRAMS[:6] == tuple(RECIPE.SHARED)
    keys = [op[0] for job in context["jobs"] for op in job["ops"]]
    assert len(keys) == len(set(keys))
    assert [key for key in keys if "." not in key] == list(RECIPE.SHARED.values())
    # A skim one half takes deeper than the other: each half is consistent
    # in itself, so only the comparison of their shared programs can refuse.
    plan = copy.deepcopy(PLAN)
    back = next(part for part in plan["parts"] if part["id"] == "back")
    back["parameters"]["bottom_skim_mm"] = PLAN["parameters"]["bottom_skim_mm"] + 0.1
    back["parameters"]["bottom_level_mm"] = PLAN["parameters"]["bottom_level_mm"] - 0.1
    with pytest.raises(ValueError, match="derive different programs"):
        _context(plan)


def test_squaring_sequence_uses_vise_rod_before_flat_parallel_clamping(context) -> None:
    # True 6-sided squaring: Setup 2 skims B (flat on raw bar), Setup 3 puts
    # machined B on fixed jaw + vise rod on raw opposite face to cut M square
    # to B, Setup 4 puts B down and machined M on fixed jaw + vise rod on raw
    # outside face to cut Top parallel to B and square to M; Setups 5-10 then
    # grip machined parallel faces flat.
    by_title = {setup["title"]: setup for setup in PLAN["setups"]}
    for title in ("Mating face skim", "Top face to the height"):
        hold = by_title[title]["vise_hold"]
        assert hold["fixed_jaw_face"] == "machined", title
        assert hold["moving_jaw_face"] == "as_bought", title
        assert hold["moving_jaw_contact"] == "rod", title
    # Both rod setups carry a vise rod keep-out box in cam.py.
    for program in ("sh-column-clamp-02-mating", "sh-column-clamp-03-height"):
        boxes = [
            box["name"]
            for p, check, kwargs in context["expect"]
            if p == program and check == "keep_out"
            for box in kwargs["boxes"]
        ]
        assert "vise rod" in boxes, program
    # Setup 5 (sawn end down) does not claim "both parallels pinned" and squares
    # machined M against the 1-2-3 block before tightening.
    first_end = by_title["First end"]
    assert "both parallels pinned" not in first_end["holding"]
    assert "1-2-3 block" in first_end["operations"][0]["instruction"]
    # Setup 6 gangs two blanks per clamping on four 5/8 in parallels bridging
    # both ground bed slideways (Z0 probed on fixed-jaw parallel before loading).
    length = by_title["Other end to the width: two blanks per clamping"]
    assert length["vise_hold"]["parallel_height_mm"] == "{{process.parallel_height_mm}}"
    assert "Before the first pair goes in" in length["operations"][0]["instruction"]
    # Setups 8 and 9 unclamp every half between files: the first file scribes
    # N at the work stop, and each later file seats that scribed end there, so
    # no half comes back end-for-end between its spot and its drill.
    for title in ("Backs: drill and tap both ears", "Fronts: drill both ear holes"):
        runs = [
            op["instruction"]
            for op in by_title[title]["operations"]
            if op["instruction"].startswith("Each ") and "run sh-column-clamp-" in op["instruction"]
        ]
        assert len(runs) >= 2, title
        assert "scribe N" in runs[0], title
        for later in runs[1:]:
            assert "scribed N end against the work stop" in later, (title, later)
    # Setup 11 Z0 probe stays clear of the worst-case far #8-32 tapped exit,
    # fixed jaw, far end, and half-bore.
    face_off = by_title["Backs: face the grip offset off the mating face"]
    m = re.search(r"G0 X-([.\d]+) Y(-?[.\d]+)", face_off["operations"][0]["instruction_detailed"])
    assert m, "Setup 11 Z0 probe G0 coordinate missing"
    px_in, py_in = float(m.group(1)), float(m.group(2))
    probe_r_in = 0.0571
    tap_major_r_in = 0.164 / 2
    # X0 is N, so the far end stands at the width: clear of it on the
    # shortest back (width_min 1.880), and of the fixed jaw (Y=0).
    assert 1.880 - px_in - probe_r_in > 0.02
    assert -py_in - probe_r_in > 0.04
    # Clear of worst-case far tapped hole (ear_far_max 1.638 + wander .0035 = 1.6415 from N;
    # ear_y_min .311 - wander .0035 = .3075; the tap's wander over the .670 deepest back)
    hole_dist = ((px_in - 1.6415) ** 2 + (py_in - (-0.3075)) ** 2) ** 0.5
    assert hole_dist > probe_r_in + tap_major_r_in + 0.02
    # Every hand-authored diagram with a work stop uses class="stop-rod".
    diag_dir = _process_plans.plan_path(STEM).parent / "diagrams"
    for svg_name in ("bottom.svg", "mating.svg", "height.svg", "first-end.svg", "length.svg", "face-off.svg"):
        svg_text = (diag_dir / svg_name).read_text(encoding="utf-8")
        assert 'class="stop-rod"' in svg_text, svg_name


def test_no_touch_off_is_taken_with_the_work_stop_between_the_jaws() -> None:
    # CodeRabbit, 2026-11-24: the rod left locked from the setup before can
    # lie under the end mill when it comes down beside the blank for Z0. No
    # posted program's keep-out covers a hand move. Owner 2026-11-25: "Nothing
    # on the sheet; the standing page and the pictures carry it": printed
    # once on the standing page the sheet points to, drawn in the pictures
    # (whose alt text may say it), and not repeated in the setups' text; the
    # stop is set only after a setup's touch-offs.
    assert PLAN["standing"] is True
    assert "standing-mill" in SHOP["standing"]["notes"]
    rows = dict(SHOP["notes"]["standing-mill"]["rows"])
    rule = "slide it out before a touch-off beside the work"
    assert rule in rows["Work stop"]

    def printed(node: object) -> list[str]:
        if isinstance(node, str):
            return [node]
        if isinstance(node, list):
            return [text for item in node for text in printed(item)]
        if isinstance(node, dict):
            return [
                text
                for key, value in node.items()
                if key != "diagram"
                for text in printed(value)
            ]
        return []

    assert not [text for text in printed(PLAN) if "drawn back" in text]
    mill = [setup for setup in PLAN["setups"] if setup.get("programs")]
    assert len(mill) == 10
    no_stop = {
        "Seat check, then the pair bore: each back bolted to its front",
    }
    # Owner 2026-12-12: the stop and every zero stand from Setup 2; the backs'
    # holes keep every zero and the stop of the outside faces.
    stop_stands = {"Mating face skim", "Top face to the height", "Backs: drill and tap both ears"}
    first_pair = "Before the first pair goes in"
    setup_6 = next(s for s in mill if s["title"] == "Other end to the width: two blanks per clamping")
    for key in ("instruction", "instruction_detailed"):
        assert first_pair in setup_6["operations"][0][key], key
    resolved_setups = _process_plans.resolve_plan_refs({"setups": PLAN["setups"]})["setups"]
    for setup in mill:
        resolved_setup = resolved_setups[PLAN["setups"].index(setup)]
        operations = resolved_setup["operations"]
        stops = [
            index
            for index, operation in enumerate(operations)
            if operation.get("tool") == "work-stop"
        ]
        if resolved_setup["title"] in no_stop:
            assert not stops, resolved_setup["title"]
            assert "No work stop here." in resolved_setup["datum"], resolved_setup["title"]
            continue
        if resolved_setup["title"] in stop_stands:
            assert not stops, resolved_setup["title"]
            assert re.search(r"work stop stand from Setup \d", resolved_setup["datum"]), resolved_setup["title"]
            assert not [
                operation
                for operation in operations
                if re.search(r"3D probe|Zero tab|Z zero|`G54` [XYZ]0|Repeat Setup \d's", operation["instruction"] + operation.get("instruction_detailed", ""))
            ], resolved_setup["title"]
            continue
        (stop,) = stops
        # Every zero of the setup is taken before the stop goes in.
        zeros = [
            index
            for index, operation in enumerate(operations)
            if re.search(r"`G54` [XZ]0|Repeat Setup \d's", operation["instruction"])
        ]
        assert zeros and max(zeros) < stop, resolved_setup["title"]


def test_a_rewrite_inside_one_clock_tick_is_read_again(tmp_path) -> None:
    # Codjiflo, 2026-11-25: the parse was cached on the file's mtime, which a
    # rewrite inside one clock tick keeps.
    plan = tmp_path / "pair" / "plan.toml"
    plan.parent.mkdir()
    row = '[[parts]]\nid = "a"\nfile = "../../out/features/{}/features.toml"\n'
    plan.write_text(row.format("p_a"), encoding="utf-8")
    stamp = plan.stat()
    assert _process_plans.family_parts("pair", tmp_path) == {"a": "p_a"}
    plan.write_text(row.format("p_b"), encoding="utf-8")
    os.utime(plan, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert _process_plans.family_parts("pair", tmp_path) == {"a": "p_b"}


def test_a_depth_remedy_puts_z0_back_only_after_the_recut() -> None:
    # One file faces every outside face (owner 2026-12-16, one depth since
    # 2026-12-18): each half's remedy re-runs it with Z0 lowered, re-checks,
    # then puts Z0 back for the next blank.
    remedies = [
        operation["instruction"]
        for setup in PLAN["setups"]
        for operation in setup["operations"]
        if re.match(r"A (front|back)'s depth over", operation["instruction"])
    ]
    assert len(remedies) == 2
    for text in remedies:
        assert text.index("sh-column-clamp-06-face again and re-check") < text.index(
            "`G10 L20 P1 Z<the DRO Z − the written excess>`"
        ) < text.index("Z0 goes back for the next blank")
    # Both of Setup 6's texts put Z0 back after an oversize re-cut for the next pair.
    (width,) = [
        operation
        for setup in PLAN["setups"]
        for operation in setup["operations"]
        if "run sh-column-clamp-05-length again" in operation["instruction"]
    ]
    assert "put `G54` Z back for the next pair" in width["instruction"]
    assert "Z0 goes back for the next pair" in width["instruction_detailed"]


def test_a_peck_that_is_not_a_positive_step_is_refused() -> None:
    for peck in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="not a positive step"):
            RECIPE._pecked((0.0, 0.0), 0.0, -10.0, peck, 5.0)
    assert RECIPE._pecked((0.0, 0.0), 0.0, -10.0, 4.0, 5.0)


def test_a_family_plan_binds_each_part_once_to_its_scoped_manifest(tmp_path) -> None:
    def parts(*rows: tuple[str, str]) -> dict[str, str]:
        plan = tmp_path / "pair" / "plan.toml"
        plan.parent.mkdir(exist_ok=True)
        plan.write_text(
            "".join(
                f'[[parts]]\nid = "{part}"\nfile = "{file}"\n' for part, file in rows
            ),
            encoding="utf-8",
        )
        return _process_plans.family_parts("pair", tmp_path)

    scoped = "../../out/features/{}/features.toml".format
    assert parts(("a", scoped("p_a")), ("b", scoped("p_b"))) == {"a": "p_a", "b": "p_b"}
    with pytest.raises(ValueError, match="share the id 'a'"):
        parts(("a", scoped("p_a")), ("a", scoped("p_b")))
    with pytest.raises(ValueError, match="two \\[\\[parts\\]\\] bind one manifest"):
        parts(("a", scoped("p_a")), ("b", scoped("p_a")))
    # A manifest of that name elsewhere is not the part's scoped one.
    for elsewhere in (
        "../../archive/features/p_a/features.toml",
        "features/p_a/features.toml",
    ):
        with pytest.raises(ValueError, match="not its ../../out/features"):
            parts(("a", elsewhere), ("b", scoped("p_b")))


def test_the_sheet_names_exactly_the_recipes_programs() -> None:
    listed = [name for setup in PLAN["setups"] for name in setup.get("programs", ())]
    assert sorted(listed) == sorted(PROGRAMS)
    setups = PLAN_TEXT[PLAN_TEXT.index("[[setups]]") :]
    assert set(
        re.findall(
            r"\bsh-column-clamp(?:-front|-back)?-\d\d-[a-z0-9-]*[a-z0-9]", setups
        )
    ) == set(PROGRAMS)
    # A setup of one half runs only that half's files; a shared one (every
    # blank, or the bolted pair it serves) only the family's.
    for setup in PLAN["setups"]:
        owners = {
            re.fullmatch(
                r"sh-column-clamp(?:-(front|back))?-\d\d-[a-z0-9-]+", name
            ).group(1)
            for name in setup.get("programs", ())
        }
        if "serves" in setup:
            assert owners == {None}, setup["title"]
        elif setup.get("part") == "front":
            assert owners == {"front"}, setup["title"]
        elif setup.get("part") == "back":
            assert owners == {"back"}, setup["title"]
        else:
            # Every blank, or both halves' outside faces side by side.
            assert owners <= {None} or owners == {"front", "back"}, setup["title"]


def test_the_backs_are_marked_k_and_the_fronts_f() -> None:
    # Owner ruling 2026-11-24: B is the bottom face's mark, so no blank is B1-B3.
    assert not re.search(r"\bB[1-3]\b", PLAN_TEXT)
    assert "F1, F2, F3 (fronts) and K1, K2, K3 (backs)" in PLAN_TEXT


def test_the_bar_covers_the_blanks_and_kerfs() -> None:
    numbers = PLAN["parameters"]
    assert numbers["blank_count"] == numbers["quantity"] * len(PARTS)
    assert numbers["sawn_bar_length_in"] == pytest.approx(
        numbers["blank_count"] * numbers["blank_length_max_in"]
        + (numbers["blank_count"] - 1) * numbers["kerf_in"]
    )


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == set(PROGRAMS)


def test_no_cutter_comes_within_the_promised_clearance_of_the_work_stop(
    context, tmp_path
) -> None:
    # Owner ruling 2026-11-24: "Yes, use the work stop for X0". Every
    # single-blank program keeps out of the rod, its top raised by the plan's
    # clearance; Setup 6 (all six blanks) and Setup 10 (bolted pair) have no stop.
    numbers = PLAN["parameters"]
    top = numbers["stop_rod_top_max_mm"] + numbers["stop_clear_min_mm"]
    rods: dict[str, list[dict]] = {}
    for program, check, kwargs in context["expect"]:
        if check == "keep_out":
            rods.setdefault(program.partition("@")[0], []).extend(
                box for box in kwargs["boxes"] if box["name"] == "work stop rod"
            )
    no_stop = {
        "sh-column-clamp-13-pair-bore",
        "sh-column-clamp-14-bore-open",
    }
    assert all(not rods[name] for name in no_stop)
    assert all(rods[name] for name in set(rods) - no_stop)
    assert set(rods) == set(PROGRAMS) - {
        "sh-column-clamp-back-09-tap-1",
        "sh-column-clamp-back-10-tap-2",
    }
    # Lying, the stacks' top is Z0: the rod's box stands the clearance over it.
    assert [box["z_top"] for box in rods["sh-column-clamp-03-height"]] == [
        pytest.approx(top)
    ]
    # The stop's base moves once: on the left through Setup 8 (the outside
    # faces and the backs' holes), on the right from the fronts' holes
    # (Setup 9), also for the backs' face-off (Setup 11), against N.
    assert rods["sh-column-clamp-front-11-spot"][0]["x"][0] == 0.0
    assert rods["sh-column-clamp-front-12-drill"][0]["x"][0] == 0.0
    assert rods["sh-column-clamp-back-15-face-off"][0]["x"][0] == 0.0
    for name in ("sh-column-clamp-06-face", "sh-column-clamp-back-08-drill"):
        assert rods[name][0]["x"][1] == 0.0, name
    # A rod set .068 higher than the plan allows is under Setup 4's top-face
    # cut at .630, the lowest facing cut over it since the back's face-off
    # rose to .665 (owner ruling 2026-12-18).
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_rod_top_max_mm"] = 12.9
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program for f in hits} == {"sh-column-clamp-03-height.nc"}


def test_each_halfs_other_half_depth_matches_the_mates_manifest() -> None:
    """#3255: each half's other_half_depth_* matches its mate's manifest band."""
    parts = {part["id"]: part["parameters"] for part in PLAN["parts"]}
    front_bar_depth = FEATURES["front"]["features"]["bar_face"]["depth"]
    assert [
        parts["back"]["other_half_depth_min_mm"],
        parts["back"]["other_half_depth_max_mm"],
    ] == pytest.approx(front_bar_depth, abs=1e-4)

    back_depth = FEATURES["back"]["features"]["back_face"]["depth"]
    grip_offset = FEATURES["back"]["features"]["mating_face"]["grip_offset_nominal"]
    assert [
        parts["front"]["other_half_depth_min_mm"],
        parts["front"]["other_half_depth_max_mm"],
    ] == pytest.approx([d + grip_offset for d in back_depth], abs=1e-4)


@pytest.mark.parametrize(
    ("half", "key", "value", "detail"),
    [
        ("front", "other_half_depth_min_mm", 15.0, "other_half_depth_min_mm"),
        ("front", "other_half_depth_max_mm", 16.0, "other_half_depth_max_mm"),
        ("back", "other_half_depth_min_mm", 17.0, "other_half_depth_min_mm"),
        ("back", "other_half_depth_max_mm", 17.8, "other_half_depth_max_mm"),
        ("front", "upright_top_max_mm", 50.0, "upright_top_max_mm"),
        ("front", "bottom_level_mm", 18.0, "bottom_level_mm"),
        ("front", "mating_level_mm", 18.0, "mating_level_mm"),
        ("front", "width_pair_min_mm", 30.0, "width_pair_min_mm"),
        ("front", "width_pair_max_mm", 35.0, "width_pair_max_mm"),
        ("front", "vise_rod_dia_mm", 12.0, "vise rod"),
        ("front", "stop_rod_top_min_mm", 3.0, "does not reach above Setup 4"),
        ("front", "blank_length_min_in", 1.88, "under the width"),
        ("front", "drill_tip_height_mm", -2.0, "drill_tip_height_mm"),
        ("front", "spot_dia_mm", 4.8, "between the pilot"),
        ("front", "lying_grip_mm", 7.5, "lying_grip_mm"),
        ("back", "drill_tip_height_mm", -2.5, "drill_tip_height_mm"),
        ("back", "spot_dia_mm", 3.6, "under the #29"),
        ("back", "tap_stack_max_mm", 270.51, "tap_stack_max_mm"),
        ("back", "bore_finish_stock_mm", 0.05, "leaves a core"),
        ("back", "bore_feed_per_min_mm", 565.4, "bore_feed_per_min_mm"),
        ("back", "pair_jaw_span_mm", 100.0, "pair_jaw_span_mm"),
        ("back", "parallel_thickness_mm", 4.5, "parallel reaches under the bore"),
        ("back", "pair_jaw_inset_mm", 55.33, "tips off the vise bed"),
        ("back", "pair_jaw_inset_mm", 110.0, "past an end of the front's parallel"),
        ("back", "vise_pair_inset_mm", -55.33, "vise_pair_inset_mm"),
        ("back", "spacer_block_width_mm", 38.1, "screw heads"),
        ("back", "screw_length_mm", 35.0, "stand out"),
        ("back", "screw_tip_least_pair_mm", 0.762, "screw_tip_least_pair_mm"),
        ("back", "screw_tip_below_min_mm", 2.8, "least pair's screw tip"),
        ("back", "screw_tip_below_min_mm", 0.0254, "caliper repeatability"),
        ("back", "bore_mill_projection_min_mm", 25.4, "holder's face"),
        ("back", "grip_offset_mm", 0.635, "export's grip offset"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(
    half, key, value, detail
) -> None:
    # The number is seeded where the plan keeps it: a half's own table, or
    # the shared one (then both halves read it, and the named half refuses).
    plan = copy.deepcopy(PLAN)
    own = next(part for part in plan["parts"] if part["id"] == half)["parameters"]
    (own if key in own else plan["parameters"])[key] = value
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


@pytest.mark.parametrize("half", list(PARTS))
def test_each_half_ear_drill_reaches_its_plan_tip_height(context, half) -> None:
    # The ear drill's deepest Z is the half's own drill tip height, past the
    # mating face: no other number in the recipe may stand in for it (#4345).
    own = next(part for part in PLAN["parts"] if part["id"] == half)["parameters"]
    tip = (own if "drill_tip_height_mm" in own else PLAN["parameters"])[
        "drill_tip_height_mm"
    ]
    depths = [
        float(match.group(1))
        for line in _lines(context, f"{half}.ear_drill")
        if (match := re.match(r"G1 Z(-?[\d.]+)", line))
    ]
    assert min(depths) == pytest.approx(tip, abs=1e-3)


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # The first face pass moved onto the part's middle: a full-width slot.
        (
            "outside_face",
            lambda line: line.startswith("G0 X") and " Y" in line,
            lambda line: line.split(" Y")[0] + " Y-8.001",
            "face",
        ),
        # An ear hole drilled short of its exit.
        (
            "front.ear_drill",
            lambda line: line == "G1 Z-2.496 F{feed}",
            lambda line: "G1 Z-1.000 F{feed}",
            "holes",
        ),
        # A tap drill's peck re-entry rapided past the depth already drilled.
        (
            "back.ear_drill",
            lambda line: line == "G0 Z8.755",
            lambda line: "G0 Z7.000",
            "rapid",
        ),
        # The bore's finish turn run conventional (G2).
        (
            "back.pair_bore",
            lambda line: line.startswith("G3 X17.551"),
            lambda line: "G2" + line[2:],
            "bounds",
        ),
        # The bore's finish radius stepped out .010 too far: oversize.
        (
            "back.pair_bore",
            lambda line: line == "G1 X30.455 F{feed}",
            lambda line: "G1 X30.709 F{feed}",
            "bounds",
        ),
        # A tap stop that holds (M0) instead of ending Idle.
        (
            "back.tap_1",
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

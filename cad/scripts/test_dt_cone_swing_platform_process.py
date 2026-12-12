"""The cone swing platform's CAM recipe agrees with its model and plan.

``cad/process/dt_cone_swing_platform/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features the
``flat_bar`` adapter binds) with no FreeCAD and no SolidWorks, and refuses
any plan number that disagrees with the model, the shop or the holding. The
posted programs are stood in for by the recipe's own section lines under the
grbl post's tool-change block (a tap stop's own lines as it posts them), so
every check the recipe declares runs on them, and seeded faults show each
check catches what it guards.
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

STEM = "dt_cone_swing_platform"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "platform.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min; a tap stop's M6 block and its own lines."""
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
            if key in ctx["manual"]:
                stop = ctx["manual"][key]
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{stop['tool']} {stop['label']}, {stop['setting']}",
                    f"M6 T{stop['tool']}",
                    *stop["gcode"],
                ]
                continue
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
        if not all(key in ctx["manual"] for key in keys):
            text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _lines(ctx: dict, key: str) -> list[str]:
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def test_context_numbers_the_tools_and_places_the_holes(ctx) -> None:
    assert ctx["numbers"] == {
        "em-quarter": 1,
        "em-eighth": 2,
        "spot": 3,
        "drill-31": 4,
        "drill-b": 5,
        "reamer": 6,
        "drill-7": 7,
        "drill-l": 8,
        "drill-25": 9,
        "drill-43": 10,
        "tap-guide": 11,
    }
    holes = {
        program: (kwargs["centres"], kwargs["z_bottom"])
        for program, check, kwargs in ctx["expect"]
        if check == "holes"
    }
    # Setup 2: the pivot 236.997 from the sawn south end and 16.225 (E to the
    # pivot, square to E) from the fixed jaw; the B drill into air.
    assert holes["dt-cone-swing-platform-01-holes@4"] == ([(236.997, -16.225)], -8.793)
    # Setup 4: the B drill on 2.0 into the plate under the bore, the reamer
    # 1.5 in; G54 on the pivot.
    assert holes["dt-cone-swing-platform-05-seat-drills@0"] == ([(0.0, 0.0)], -3.816)
    assert holes["dt-cone-swing-platform-05-seat-drills@1"] == ([(0.0, 0.0)], -1.5)
    outline = next(
        kw for p, c, kw in ctx["expect"] if p == "dt-cone-swing-platform-08-outline" and c == "outline"
    )
    assert [p["offset"] for p in outline["passes"]] == [3.429, 3.175]
    assert [len(p["levels"]) for p in outline["passes"]] == [8, 2]


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"faced_length_mm": 244.0}, "faced_length_mm"),
        ({"s2_overhang_min_mm": 30.0}, "south hole reaches the jaws"),
        ({"s2_overhang_max_mm": 60.0}, "north hole reaches the jaws"),
        ({"wedge_y_mm": 20.0}, "swath"),
        ({"clear_offset_mm": 4.5}, "SE corner"),
        ({"holddown_seat_depth_mm": 9.0}, "seat's cone"),
        ({"tap_4_40_turns": 12, "tap_4_40_depth_mm": 7.62}, "full threads"),
        ({"spot_dia_mm": 3.1}, "under every drill"),
        ({"drill_projection_min_mm": 15.0}, "nose reaches the jaw tops"),
        ({"ream_past_mm": 1.0}, "ream_tip_mm"),
        ({"outline_levels": 6}, "outline_level_mm"),
        ({"pivot_plate_x_mm": 300.0}, "pivot_plate_x_mm"),
        ({"jack_inset_in": 1.5}, "marked-end jack reaches the jaws"),
        ({"plate_wall_left_x_mm": 76.2}, "more than 1 in off the left wall"),
        ({"pivot_block_y_mm": 66.0}, "wedge hole through the plate lies over"),
        ({"pivot_block_x_mm": 330.0}, "holddown is not over the pivot block"),
        ({"post_screw_washers_mm": 0.0}, "does not end flush"),
        # The FIT branch's printed relief width band is the drawing's.
        ({"relief_width_max_mm": 11.43}, "relief_width_max_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(changes, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(changes)
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``key`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = _lines(seeded, key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


def _shift_x(line: str, by: float) -> str:
    return re.sub(
        r"X(-?\d+\.\d+)", lambda m: f"X{float(m.group(1)) + by:.3f}", line, count=1
    )


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # The NE round's rough arc ended 0.5 mm inside the part.
        (
            "outline",
            lambda line: line.startswith("G3 "),
            lambda line: _shift_x(line, -0.5),
            "outline",
        ),
        # The south end's last level stopped short of the bar's underside.
        (
            "ends",
            lambda line: line == "G1 Z-6.731 F{feed}",
            lambda line: "G1 Z-4.000 F{feed}",
            "cleared",
        ),
        # The counterbore's helix run .012 deep.
        (
            "holddown_cbore",
            lambda line: "Z-3.505" in line,
            lambda line: line.replace("Z-3.505", "Z-3.805"),
            "bounds",
        ),
        # The B drill stopped short of the plate under the bore.
        (
            "pivot_redrill",
            lambda line: line == "G1 Z-3.816 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        # The reamer rapided out of the bore.
        (
            "pivot_ream",
            lambda line: line.startswith("G1 Z7.477"),
            lambda line: "G0 Z7.477",
            "feed_out",
        ),
        # The #7 brought onto the marked end's jack (rigidity, 2026-11-29).
        (
            "post_drills",
            lambda line: line.startswith("G0 X29.328"),
            lambda line: _shift_x(line, -8.0),
            "keep_out",
        ),
        # The relief's round cut climb (G3).
        (
            "relief",
            lambda line: line.startswith("G2 "),
            lambda line: "G3" + line[2:],
            "bounds",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


FIXTURES = tomllib.loads(
    (Path(__file__).resolve().parents[1] / "config" / "shop-equipment" / "fixtures.toml").read_text(
        encoding="utf-8"
    )
)["fixtures"]


def _keep_outs(ctx: dict) -> dict[str, dict]:
    return {name: kw for name, check, kw in RECIPE.expectations(ctx) if check == "keep_out"}


def test_setup_2_jacks_prop_both_overhangs_clear_of_every_cut(ctx) -> None:
    # Rigidity (owner ruling 2026-11-29, rule T9): a Little Giant jack screw
    # on a 1-2-3 block lying flat under each overhang, on the bar's centre
    # line; every station of dt-cone-swing-platform-01-holes past the jaws'
    # ends lies within 1 in of a jack, and every cutter and drill keeps off
    # the jacks' heads (the posted files' keep_out passes in the test above).
    p = PLAN["parameters"]
    keep = _keep_outs(ctx)
    jacks = None
    for k in range(6):
        circles = keep[f"dt-cone-swing-platform-01-holes@{k}"]["circles"]
        assert jacks is None or circles == jacks
        jacks = circles
    width = p["blank_width_in"] * 25.4
    inset = p["jack_inset_in"] * 25.4
    assert [c["centre"] for c in jacks] == [
        pytest.approx([inset, -width / 2], abs=1e-3),
        pytest.approx([p["blank_length_min_mm"] - inset, -width / 2], abs=1e-3),
        pytest.approx([p["blank_length_max_mm"] - inset, -width / 2], abs=1e-3),
    ]
    assert all(c["z_top"] == pytest.approx(-p["blank_thickness_min_mm"]) for c in jacks)
    # The stations: every hole, and both end passes along the bar's centre.
    holes = next(
        kw["centres"]
        for name, check, kw in RECIPE.expectations(ctx)
        if name == "dt-cone-swing-platform-01-holes@1" and check == "holes"
    )
    faced = p["faced_length_mm"] + p["south_face_mm"]
    stations = [*holes, (p["south_face_mm"], -width / 2), (faced, -width / 2)]
    jaw_left = p["s2_overhang_max_mm"]
    jaw_right = p["s2_overhang_min_mm"] + p["vise_jaw_width_mm"]
    for q in stations:
        past = max(jaw_left - q[0], q[0] - jaw_right, 0.0)
        near = min(
            ((c["centre"][0] - q[0]) ** 2 + (c["centre"][1] - q[1]) ** 2) ** 0.5 for c in jacks
        )
        assert past <= 25.4 or near <= 25.4, q
    # Each jack reaches the blank's far face: the marked end's Little Giant
    # from a block lying flat, the pivot end's machinist's jack from the
    # table (the shop owns one of each).
    far_face_in = (p["vise_bed_height_mm"] + p["parallel_height_mm"]) / 25.4
    low, high = FIXTURES["jack-screw-set-hhip-3900-0266"]["range_in"]
    assert low < far_face_in - 1.0 < high
    low, high = FIXTURES["machinists-jack-hhip-3900-0070"]["range_in"]
    assert low < far_face_in < high
    holding = PLAN["setups"][1]["holding"]
    assert "Little Giant jack screw standing on a 1-2-3 block lying flat" in holding
    assert "machinist's jack (3–4 in) standing on the table" in holding
    # The jacks come down before the vise opens: the setup's last op.
    assert "Lower both jacks, then unclamp" in PLAN["setups"][1]["operations"][-1]["instruction"]


def test_setup_2_jack_windows_stay_clear_of_every_cut(ctx, tmp_path) -> None:
    # A jack the vise keeps from its place moves anywhere in its window
    # (process.jack_window_*): cam.py's own keep_out, re-run on the posted
    # dt-cone-swing-platform-01-holes with the jack heads at each window's
    # corners and middles (the pivot end's at both sawn lengths), finds
    # nothing; every point keeps the end pass and the pivot within 1 in.
    p = PLAN["parameters"]
    _post(ctx, tmp_path)
    keep = _keep_outs(ctx)
    proto = keep["dt-cone-swing-platform-01-holes@0"]["circles"][0]

    def grid(lo: float, hi: float) -> list[float]:
        return [lo * 25.4, (lo + hi) / 2 * 25.4, hi * 25.4]

    def window(end: str) -> list[tuple[float, float]]:
        insets = grid(p[f"jack_window_{end}_inset_min_in"], p[f"jack_window_{end}_inset_max_in"])
        from_e = grid(p[f"jack_window_{end}_from_e_min_in"], p[f"jack_window_{end}_from_e_max_in"])
        lengths = [None] if end == "marked" else [p["blank_length_min_mm"], p["blank_length_max_mm"]]
        return [
            (i if length is None else length - i, -e)
            for i in insets
            for e in from_e
            for length in lengths
        ]

    points = window("marked") + window("pivot")
    circles = [{**proto, "name": f"jack at {q}", "centre": [round(q[0], 3), round(q[1], 3)]} for q in points]
    checks = [
        (name, "keep_out", {**kw, "circles": circles})
        for name, kw in keep.items()
        if name.startswith("dt-cone-swing-platform-01-holes@")
    ]
    assert len(checks) >= 6
    assert cam_nc.verify(checks, tmp_path) == []
    faced = p["faced_length_mm"] + p["south_face_mm"]
    width = p["blank_width_in"] * 25.4
    for q in window("marked"):
        assert ((q[0] - p["south_face_mm"]) ** 2 + (q[1] + width / 2) ** 2) ** 0.5 <= 25.4
    holes = next(
        kw["centres"]
        for name, check, kw in RECIPE.expectations(ctx)
        if name == "dt-cone-swing-platform-01-holes@1" and check == "holes"
    )
    pivot = next(q for q in holes if abs(q[0] - p["pivot_x2_mm"]) < 1e-3)
    for q in window("pivot"):
        assert ((q[0] - faced) ** 2 + (q[1] + width / 2) ** 2) ** 0.5 <= 25.4
        assert ((q[0] - pivot[0]) ** 2 + (q[1] - pivot[1]) ** 2) ** 0.5 <= 25.4
    # On the vise's base: the Little Giant's 2-1/4 to 3-3/8 in reach, alone
    # or on the 1 in block, and the machinist's jack's 3 to 4 in, rounded
    # inward.
    low, high = FIXTURES["jack-screw-set-hhip-3900-0266"]["range_in"]
    assert low < p["jack_on_base_min_in"] < p["jack_on_base_max_in"] < high
    assert low + 1 < p["jack_on_base_block_min_in"] < p["jack_on_base_block_max_in"] < high + 1
    low, high = FIXTURES["machinists-jack-hhip-3900-0070"]["range_in"]
    assert low < p["machinists_jack_min_in"] < p["machinists_jack_max_in"] < high
    text = PLAN["setups"][1]["operations"][1]["instruction"]
    assert "jack_window_pivot_from_e_max_in" in text


def test_setup_3_blocks_stand_under_the_l_holes_and_the_pivot_end(ctx) -> None:
    # Rigidity (rule T9, campaign 2026-11-30): the shop's five 1-2-3 blocks
    # on edge under the spoil plate, 2 in up (room for the post screws and
    # their hex key): the L holes within 1 in of the left blocks, the pivot
    # and the hold-down over the pivot block, the wedge screw's through hole
    # and the L holes clear of every block; they stay through Setup 4.
    p = PLAN["parameters"]
    keep = _keep_outs(ctx)
    boxes = keep["dt-cone-swing-platform-04-plate-holes@1"]["boxes"]
    blocks = [b for b in boxes if b["name"].startswith("1-2-3 block")]
    assert len(blocks) == FIXTURES["blocks-123"]["pieces"] == 5
    left, pivot_block = blocks[0], blocks[-1]
    assert left["x"] == pytest.approx([p["plate_wall_left_x_mm"], p["plate_wall_left_x_mm"] + 25.4])
    assert pivot_block["x"] == pytest.approx([p["pivot_block_x_mm"], p["pivot_block_x_mm"] + 76.2])
    assert pivot_block["y"] == pytest.approx([p["pivot_block_y_mm"], p["pivot_block_y_mm"] + 25.4])

    def inside(q, b, margin):
        return b["x"][0] + margin < q[0] < b["x"][1] - margin and b["y"][0] + margin < q[1] < b["y"][1] - margin

    def clear(q, b, margin):
        return not (b["x"][0] - margin < q[0] < b["x"][1] + margin and b["y"][0] - margin < q[1] < b["y"][1] + margin)

    holes = next(
        kw["centres"]
        for name, check, kw in RECIPE.expectations(ctx)
        if name == "dt-cone-swing-platform-04-plate-holes@1" and check == "holes"
    )
    for q in holes:
        assert 0 < q[0] - left["x"][1] <= 25.4
        assert all(clear(q, b, 0.375 * 25.4 / 2) for b in blocks)
    shift = (p["pivot_plate_x_mm"], p["pivot_plate_y_mm"])
    seats = {
        name: next(
            kw["centres"][0]
            for n, check, kw in RECIPE.expectations(ctx)
            if n == f"dt-cone-swing-platform-05-seat-drills@{k}" and check == "holes"
        )
        for k, name in ((0, "pivot"), (2, "holddown"), (3, "wedge"))
    }
    plate = {name: (q[0] + shift[0], q[1] + shift[1]) for name, q in seats.items()}
    assert inside(plate["pivot"], pivot_block, 3.0)
    assert inside(plate["holddown"], pivot_block, 1.0)
    assert all(clear(plate["wedge"], b, 0.19 * 25.4 / 2) for b in blocks)
    # The op beams state that support: the drills on the pivot block, the
    # wedge's #25 a cantilever across Y off its back face.
    ops = {op.get("milling_cuts", [{}])[0].get("name"): op for op in PLAN["setups"][3]["operations"]}
    assert ops["pivot redrill"]["beam"]["hold"] == ops["holddown seat"]["beam"]["hold"] == "solid"
    assert ops["pivot redrill"]["beam"]["seat_mm"][1] == pytest.approx(pivot_block["x"][1])
    assert ops["screw seats"]["beam"]["clamp_mm"][1] == pytest.approx(pivot_block["y"][1])
    assert ops["screw seats"]["milling_cuts"][0]["stations_mm"] == pytest.approx(plate["wedge"][1], abs=0.01)
    assert "1-2-3 blocks standing on edge (2 in up" in PLAN["setups"][2]["holding"]
    assert "blocks and clamps untouched" in PLAN["setups"][3]["holding"]


def test_setup_5_checks_underside_flatness_without_milling_or_stoning() -> None:
    """#2371: Setup 5 inspects the Ra 63 as-supplied underside U on the granite
    surface plate with a .005 feeler leaf after taper profiling, separates twist
    from bow, forbids milling/facing/stoning U, and splits bow straightening
    into a conditional 1-ton arbor-press remedy op."""
    setup5 = PLAN["setups"][4]
    assert "surface-plate" in setup5["uses"]
    assert "feelers" in setup5["uses"]
    assert "arbor-press" in setup5["uses"]
    check_op, remedy_op = setup5["operations"][-2:]
    assert "surface plate" in check_op["instruction"].lower()
    assert ".005 feeler" in check_op["instruction"]
    assert "never mill, face, or stone U" in check_op["inspection"]
    assert "Twisted" in check_op["inspection"]
    assert check_op["gauge_checks"] == [{"gauge": "feeler-gauges", "nogo_mm": 0.127}]
    assert remedy_op["tool"] == "arbor-press"
    assert "arbor press" in remedy_op["instruction"].lower()
    assert "pivot bore" in remedy_op["instruction"]
    assert remedy_op["gauge_checks"] == [{"gauge": "feeler-gauges", "nogo_mm": 0.127}]

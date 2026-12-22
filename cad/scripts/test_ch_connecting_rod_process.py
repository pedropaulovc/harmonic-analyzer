"""The connecting rod's CAM recipe agrees with its model and plan.

``cad/process/ch_connecting_rod/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features the
``flat_bar`` adapter binds) with no FreeCAD and no SolidWorks, and refuses
any plan number that disagrees with the model, the shop or the holding. The
posted programs are stood in for by the recipe's own section lines under the
grbl post's tool-change block, so every check the recipe declares runs on
them, and seeded faults show each check catches what it guards.
"""

from __future__ import annotations

import copy
import math
import re
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import _shop_equipment
import cam_nc
import export_features

STEM = "ch_connecting_rod"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "rod.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section its operations' lines, the feeds in in/min, after an M6 block
    (M5, the operator's %msg, M6) where the tool changes or the program loads
    its first tool; a manual section (the saw's witness-line stop) is its own
    lines, and the section after it restarts the spindle on its M3."""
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
        sections_of = [group if isinstance(group, tuple) else (group,) for group in groups]
        previous = None
        for keys in sections_of:
            key = keys[0]
            if key in ctx["manual"]:
                manual = ctx["manual"][key]
                assert manual["tool"] == previous, "a stop on the tool running"
                text += manual["gcode"]
                continue
            job = sections[key]
            number = ctx["numbers"][job["tool"]]
            if number != previous and (
                previous is not None or name in RECIPE.LOAD_FIRST_TOOL
            ):
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                    f"M6 T{number}",
                ]
            text += [f"M3 S{job['rpm']:g}"]
            for key in keys:
                assert sections[key] is job, "a section is one Job"
                text += [
                    line.format(
                        feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}"
                    )
                    for line in lines_of[key]
                ]
            previous = number
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def _lines(ctx: dict, key: str) -> list[str]:
    return next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)


def test_context_numbers_the_tools_and_places_the_cuts(ctx) -> None:
    assert ctx["numbers"] == {
        "em-half": 1,
        "em-eighth": 2,
        "spot": 3,
        "drill-49": 4,
        "reamer-0775": 5,
        "saw": 6,
    }
    holes = {
        program: (kwargs["centres"], kwargs["z_bottom"])
        for program, check, kwargs in ctx["expect"]
        if check == "holes"
    }
    # The pin holes on the crowns' centres, a blank's width apart; the #49's
    # full diameter .5 mm and the reamer's 1.0 mm past face D.
    assert holes["ch-connecting-rod-07-pin@1"] == ([[181.866, -25.4], [181.866, -76.2]], -1.057)
    assert holes["ch-connecting-rod-07-pin@2"][1] == -1.0
    # Seven tabs per rod, each .060 thick on the shank's near face; the
    # outline in three levels.
    outline = next(
        kw for p, c, kw in ctx["expect"] if p == "ch-connecting-rod-08-outline@0" and c == "outline"
    )
    assert len(outline["tabs"]) == 14
    assert {(t["top"], t["floor"], t["thickness"]) for t in outline["tabs"]} == {
        (2.794, 1.27, 1.524)
    }
    assert outline["passes"] == [{"offset": 1.5875, "levels": [3.387, 2.201, 1.016]}]
    # The saw's two heights, each three steps into the crowns: a step is what
    # the arbor's friction drive carries with its reserve.
    saw = next(
        kw for p, c, kw in ctx["expect"] if p == "ch-connecting-rod-06-slot" and c == "side_passes"
    )
    assert (saw["final"], saw["raw"]) == (207.012, 221.744)
    assert saw["max_step"] == pytest.approx(14.732 / 3)
    # The end trim: two passes of 1/16 in from the longest blank's end to the
    # crowns, each 6.6 mm deep, on the measured deep setting.
    trim = next(
        kw for p, c, kw in ctx["expect"] if p == "ch-connecting-rod-04-end-trim" and c == "side_passes"
    )
    assert (
        trim["final"],
        trim["raw"],
        trim["max_step"],
        trim["direction"],
        trim["max_stepdown"],
    ) == (193.169, 196.342, 1.5865, 1, 6.6)


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


def test_two_tabs_are_milled_off_and_the_beam_hangs_on_the_other_five(ctx) -> None:
    """Owner ruling 2026-12-21 (#4729): two nonadjacent tabs between the end
    ones, cut last, never deeper than the outline; the setup's bending check
    counts only the tabs that stay."""
    assert [name for name, _ops in RECIPE.PROGRAMS][-1] == "ch-connecting-rod-09-tabs"
    of = {p: kw for p, c, kw in ctx["expect"] if c == "outline"}
    outline, off = of["ch-connecting-rod-08-outline@0"], of["ch-connecting-rod-09-tabs"]
    p = PLAN["parameters"]
    milled = {p["tab_milled_1"], p["tab_milled_2"]}
    cut = [
        tab["name"]
        for tab in outline["tabs"]
        for e in off["elements"]
        if min(e["start"][0], e["end"][0]) < tab["x"][0]
        and tab["x"][1] < max(e["start"][0], e["end"][0])
        and tab["y"][0] < e["start"][1] < tab["y"][1]
    ]
    assert cut == [f"rod {k} {tab}" for k in (1, 2) for tab in ("top x27", "top x83")]
    levels = off["passes"][0]["levels"]
    assert levels[-1] == outline["passes"][0]["levels"][-1] > 0
    assert max(a - b for a, b in zip([p["tab_top_mm"], *levels], levels)) <= p["outline_level_max_mm"]
    (setup,) = [s for s in PLAN["setups"] if s["id"] == "face-f-tabs-off"]
    kept = [f"{{{{process.tab_station_{k}_mm}}}}" for k in range(1, 8) if k not in milled]
    assert setup["beam"]["clamps_mm"] == setup["beam"]["tabs"]["stations_mm"] == kept


def test_the_saw_is_mounted_and_moved_only_where_its_arbor_clears(ctx) -> None:
    p = PLAN["parameters"]
    # ch-connecting-rod-05-finish-2 ends with T2 parked over the touch-off
    # station after the band: up, then X, then Y.
    assert _lines(ctx, "band_2")[-3:] == [
        f"G0 Z{p['saw_park_z_mm']:.3f}",
        f"G0 X{p['saw_touch_x_mm']:.3f}",
        "G0 Y-25.400",
    ]
    # ch-connecting-rod-06-slot rises straight up from the touch-off before any X or Y move, and
    # moves between passes at that height (down to a pass only beside the
    # load, 1 mm over the stock top).
    for key in ("slot_light", "slot"):
        lines = _lines(ctx, key)
        assert lines[0] == f"G0 Z{p['saw_clear_z_mm']:.3f}"
        assert {line for line in lines if line.startswith("G0 Z")} == {
            lines[0],
            "G0 Z7.350",
        }


def test_the_saw_runs_on_the_owned_arbor_as_its_record_gives_it() -> None:
    # The arbor's sizes in the plan are the inventory record's (inches there),
    # the saw's hole its own record's; nothing of the arbor that was to buy
    # (its spacers, its nut) is left in the plan.
    inventory = _shop_equipment.load()["tools"]
    record = inventory["saw-arbor-r8-stepped"]
    p = PLAN["parameters"]
    assert record["status"] == "on_hand" and record["keyed"] is False
    for key, field in (
        ("saw_arbor_body_dia_mm", "body_dia_above_saw_in"),
        ("saw_arbor_cap_dia_mm", "cap_dia_in"),
        ("saw_arbor_cap_thickness_mm", "cap_thickness_in"),
        ("saw_arbor_screw_head_dia_mm", "screw_head_dia_in"),
        ("saw_arbor_nose_to_cap_mm", "below_spindle_nose_in"),
    ):
        assert p[key] == pytest.approx(record[field] * 25.4, abs=1e-4), key
    # The thread, its engagement and the clamp torque are the record's.
    assert p["saw_clamp_torque_nm"] == record["clamp_torque_nm"]
    assert record["screw_thread"].startswith(f"M{p['saw_screw_dia_mm']:g} x ")
    assert (
        p["saw_screw_engagement_no_saw_mm"] == record["screw_engagement_no_saw_mm"]
    )
    assert p["saw_bore_mm"] == pytest.approx(
        inventory["slitting-saw-2-75-064"]["bore_in"] * 25.4
    )
    arbor = next(tool for tool in PLAN["tools"] if tool["id"] == "saw-arbor")
    assert arbor["ref"] == "saw-arbor-r8-stepped"
    # The arbor that was to buy is no tool of the plan, and its limits are no
    # parameters of it.
    assert "gear-cutter-arbor-1" not in {tool["ref"] for tool in PLAN["tools"]}
    for gone in (
        "saw_collar_dia_max_mm",
        "saw_spacer_below_min_mm",
        "saw_nut_dia_max_mm",
    ):
        assert gone not in p, gone


def test_the_slot_program_stops_after_a_light_pass_for_the_witness_lines(
    ctx, tmp_path
) -> None:
    p = PLAN["parameters"]
    # The light pass: half a step into the crowns at the near tine's wall;
    # then three steps at each level, none over the step the drive carries.
    crown = p["crown_x_mm"] + p["saw_dia_mm"] / 2
    light = _lines(ctx, "slot_light")
    assert [line for line in light if line.startswith("G1 Z")] == ["G1 Z1.702 F{feed}"]
    assert sum(
        line.startswith(f"G0 X{crown - p['slot_light_mm']:.3f} Y") for line in light
    ) == 1
    stations = [
        float(line.split()[1][1:])
        for line in _lines(ctx, "slot")
        if line.startswith("G0 X")
    ]
    assert stations == pytest.approx(
        [crown - k * p["slot_step_mm"] for k in (1, 2, 3)] * 2, abs=1e-3
    )
    # Then M5, the operator's %msg and M0; the rest restarts on its own M3.
    _post(ctx, tmp_path)
    text = (tmp_path / "ch-connecting-rod-06-slot.nc").read_text(encoding="utf-8").splitlines()
    stop = text.index("M0")
    assert text.count("M0") == 1 and "M6" not in " ".join(text)
    assert text[stop - 3 : stop - 1] == ["M5", "%wait"] and "WITNESS LINES" in text[stop - 1]
    assert text[stop + 1] == "M3 S100"
    assert sum(line.startswith("G1 Y") for line in text[:stop]) == 1


def test_each_saw_pass_starts_and_ends_clear_of_the_crowns(ctx, tmp_path) -> None:
    """#4225/#4238: each pass runs only its chord's half-width past the load at
    each end, so no tooth is in a crown where it comes down or leaves, and
    the file leaves the vise a window inside the spindle's 13.9-187.9 mm on
    the table (the saw's whole radius, 34.925 mm, past each end of the
    101.6 mm load plus 2.54 mm each way spanned 176.53 mm, 2.53 mm more than
    that 174 mm)."""
    p = PLAN["parameters"]
    r = p["saw_dia_mm"] / 2
    load = p["blanks_per_load"] * p["blank_pitch_mm"]
    for key in ("slot_light", "slot"):
        lines = _lines(ctx, key)
        for k, line in enumerate(lines):
            if not line.startswith("G0 X"):
                continue
            x, start = (float(word[1:]) for word in line.split()[1:3])
            end = float(lines[k + 3].split()[1][1:])
            d = p["crown_x_mm"] - (x - r)
            h = math.sqrt(r * r - (r - d) ** 2)
            assert start + h < -load and end - h > 0.0, line
            # Not a whole radius: the chord at the deepest limit and 2.54.
            assert end == pytest.approx(p["saw_chord_half_mm"] + 2.54, abs=1e-3)
    _post(ctx, tmp_path)
    _x, (y_lo, y_hi), _z = _gcode.reach(_gcode.read_program(tmp_path / "ch-connecting-rod-06-slot.nc"))
    assert 174.0 - (y_hi - y_lo) > 9.0


def test_a_pass_past_the_arbors_reach_is_caught_at_the_forks(ctx, tmp_path) -> None:
    # The slot's deepest pass stationed 7 mm further in than its depth: the
    # cap below the saw and the body above it meet the blanks' ends.
    seeded = _seed(
        ctx,
        "slot",
        lambda line: line.startswith("G0 X207.012 Y"),
        lambda line: line.replace("X207.012", "X200.000"),
    )
    _post(seeded, tmp_path)
    found = [f.detail for f in _findings(seeded, tmp_path) if f.check == "keep_out"]
    for part in ("the arbor's cap below the saw", "the arbor's body above the saw"):
        assert any(
            f"the blanks past the plate ({part})" in detail for detail in found
        ), part


def test_the_eighth_cutter_leaves_the_shank_corners_inside_their_limits() -> None:
    """Owner ruling 2026-11-23, tool audit Q9: the 1/8 in end mill's R.0625
    is the shank's four corners, printed R.065 (.060-.070), and no 5/64 in
    end mill recuts them; a print whose limits shut that radius out stops
    the recipe."""
    lo, hi = FEATURES["features"]["shank_right_flank"]["corner_r"]
    assert (lo, hi) == pytest.approx((0.060 * 25.4, 0.070 * 25.4))
    assert "em-5-64" not in RECIPE.CAM_TOOLS
    assert "em-5-64" not in {tool["id"] for tool in PLAN["tools"]}
    features = copy.deepcopy(FEATURES)
    features["features"]["shank_right_flank"]["corner_r"] = [0.889, 1.016]
    with pytest.raises(ValueError, match="outside the shank corners' limits"):
        RECIPE.context(features, PLAN, SHOP, "rod.step")


_PLATE_OUTLINE = re.compile(
    r'<path class="hidden" d="M([\d.]+) ([\d.]+)H([\d.]+)V([\d.]+)H\1Z"/>'
)
_TOP_SCALE = re.compile(r"(?:both views|from above) at ([\d.]+) px/mm")
_BLANK = re.compile(
    r'<rect class="part-rest" x="([\d.]+)" y="([\d.]+)" width="[\d.]+" '
    r'height="([\d.]+)"/>'
)


@pytest.mark.parametrize(
    "picture",
    [
        "face_f",
        "face_f-band",
        "face_d",
        "face_d-band",
        "face_f_finish",
        "face_f_finish-band",
        "outline",
        "fork",
    ],
)
def test_the_top_views_draw_the_support_plate_at_its_size(picture) -> None:
    """#3729: each top view's hidden support plate is the plate's milled
    width across the jaws and its length along X, at the scale the picture
    states, centred across the load of two blanks."""
    p = PLAN["parameters"]
    svg = (
        _process_plans.plan_path(STEM).parent / "diagrams" / f"{picture}.svg"
    ).read_text(encoding="utf-8")
    scale = float(_TOP_SCALE.search(svg).group(1))
    (outline,) = _PLATE_OUTLINE.findall(svg)
    x0, y0, x1, y1 = map(float, outline)
    assert x1 - x0 == pytest.approx(p["support_plate_length_mm"] * scale, abs=0.01)
    assert y1 - y0 == pytest.approx(p["support_plate_width_mm"] * scale, abs=0.01)
    # The top view's two blanks start at X0, the plate's left edge.
    blanks = [
        (float(y), float(y) + float(h))
        for x, y, h in _BLANK.findall(svg)
        if float(x) == x0
    ]
    assert len(blanks) == 2
    load_middle = (min(b[0] for b in blanks) + max(b[1] for b in blanks)) / 2
    assert (y0 + y1) / 2 == pytest.approx(load_middle, abs=0.05)


def test_each_setup_places_the_pair_by_blank_number() -> None:
    """#3728: loads are paired by thickness and all wait between Setups 2
    and 3, so each holding names which number goes against the fixed jaw:
    the lower in Setups 2 and 4, the higher in Setup 3 (the pair turned over
    as one stack). Each setup's step that clamps the next pair repeats it,
    and Setups 2 and 3 keep the unclamped load's two together."""
    resolved = _process_plans.resolve_plan_refs(PLAN)
    face_f, face_d, finish_f = resolved["setups"][1:4]
    tabs_off = resolved["setups"][6]
    assert "the lower number against the fixed jaw" in face_f["holding"]
    assert "the higher number against the fixed jaw" in face_d["holding"]
    assert "the lower number against the fixed jaw" in finish_f["holding"]

    def unclamp(setup: dict) -> str:
        (step,) = [
            op["instruction"]
            for op in setup["operations"]
            if op["instruction"].startswith("Unclamp the load")
        ]
        return step

    for setup, number in ((face_f, "lower"), (face_d, "higher")):
        assert "keep its two together" in unclamp(setup)
        assert f"{number} number against the fixed jaw" in unclamp(setup)
    assert (
        "Clamp the next pair as in Setup 4, its lower number against the fixed jaw"
        in unclamp(tabs_off)
    )


def test_x0_is_touched_once_and_the_work_stop_holds_the_left_ends(tmp_path) -> None:
    """Owner 2026-12-12: a zero is taken again only where its face moved;
    2026-11-24: the work stop holds X0; 2026-12-19: fixed-jaw Y is
    arithmetic. The unclamped plate cannot carry X0, so X0 is touched on
    Setup 2's first load, the rod is set on both left ends after it, and
    every later load, turned-over stack and reseat goes against the rod with
    no X touch; Setups 3 and 4 move Y0 from the jaw's written G54 Y."""
    resolved = _process_plans.resolve_plan_refs(PLAN)
    face_f, face_d, finish_f, fork, outline, tabs_off = resolved["setups"][1:7]
    ids = [op["id"] for op in face_f["operations"]]
    (stop,) = [op for op in face_f["operations"] if op.get("tool") == "work-stop"]
    assert ids.index("probe-y-z-face-f") < ids.index("clamp-probe-x-face-f")
    assert ids.index("clamp-probe-x-face-f") + 1 == ids.index(stop["id"])
    x0 = face_f["operations"][ids.index("clamp-probe-x-face-f")]
    assert "Zero tab X, corner BL" in x0["instruction_detailed"]
    assert "First load only" in x0["instruction"]
    assert "Status: write `G54` Y" in face_f["operations"][ids.index("probe-y-z-face-f")]["instruction_detailed"]
    assert [check["gauge"] for check in stop["gauge_checks"]] == ["calipers"]
    for setup in (face_d, finish_f, fork, outline, tabs_off):
        for op in setup["operations"]:
            text = op.get("instruction", "") + op.get("instruction_detailed", "")
            assert "Zero tab X" not in text and "Zero tab Y" not in text, op["id"]
    # Y0 from the written jaw value, read back.
    flip = next(op for op in face_d["operations"] if op["id"] == "probe-y-flip-pair")
    back = next(op for op in finish_f["operations"] if op["id"] == "probe-zero-finish-f")
    assert "d = (N − J) ÷ 25.4 + (W − 4.0000)" in flip["instruction_detailed"]
    assert "`G10 L20 P1 Y<the DRO Y + (N − J) ÷ 25.4>`" in back["instruction_detailed"]
    # Each clamping against the rod is checked closed on it.
    for op_id, setup in (
        ("clamp-probe-x-face-f", face_f),
        ("probe-y-flip-pair", face_d),
        ("reseat-blanks", face_d),
        ("probe-zero-finish-f", finish_f),
        ("unload-next-pair", tabs_off),
    ):
        op = next(op for op in setup["operations"] if op["id"] == op_id)
        assert op["gauge_checks"] == [{"gauge": "feeler-gauges", "nogo_mm": 0.0508}], op_id
    # Setup 4's clamping holds through Setup 7 (owner ruling 2026-12-11,
    # #3316), and Setup 8 gauges every rod's ring and the shank thickness.
    for op in finish_f["operations"]:
        assert "unclamp" not in op.get("instruction", "").lower()
    bench_checks = {
        check["band_mm"]
        for op in PLAN["setups"][7]["operations"]
        for check in op.get("gauge_checks", ())
        if isinstance(check, dict) and isinstance(check.get("band_mm"), str)
    }
    assert "{{cad.ring_far_face_thickness_band_mm}}" in bench_checks
    assert "{{cad.shank_far_face_thickness_band_mm}}" in bench_checks

    # Every program keeps out of the rod, on the seam only; F's finished ring
    # face, the lowest cut over it, meets a rod promised a clearance more
    # than the zones' floors leave.
    ctx = _context()
    rods = [
        (program.partition("@")[0], box)
        for program, check, kwargs in ctx["expect"]
        if check == "keep_out"
        for box in kwargs["boxes"]
        if box["name"] == "work stop rod"
    ]
    assert {program for program, _box in rods} == {name for name, _ops in RECIPE.PROGRAMS}
    pitch = PLAN["parameters"]["blank_pitch_mm"]
    for _program, box in rods:
        assert box["x"][1] == 0.0
        assert box["y"][0] < -pitch < box["y"][1] and box["y"][1] - box["y"][0] < pitch / 2
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["stop_clear_min_mm"] = 1.5
    high = _context(plan)
    _post(high, tmp_path)
    hits = [f for f in _findings(high, tmp_path) if f.check == "keep_out"]
    assert hits and all("work stop rod" in str(f) for f in hits)
    assert {f.program.partition("@")[0] for f in hits} == {"ch-connecting-rod-05-finish-2.nc"}


_NUMBER_LABEL = re.compile(
    r'<text class="label" x="[\d.]+" y="([\d.]+)" text-anchor="middle">([12])</text>'
)
_FIXED_JAW = re.compile(
    r'<text class="[\w-]+" x="[\d.]+" y="([\d.]+)" text-anchor="middle">fixed jaw</text>'
)


@pytest.mark.parametrize(
    ("picture", "at_fixed_jaw"),
    [
        ("face_f", "1"),
        ("face_f-band", "1"),
        ("face_d", "2"),
        ("face_d-band", "2"),
        ("face_f_finish", "1"),
        ("face_f_finish-band", "1"),
        ("fork", "1"),
        ("outline", "1"),
    ],
)
def test_the_top_views_label_the_pair_by_its_numbers(picture, at_fixed_jaw) -> None:
    """#3728: a top view's 1 and 2 are the pair's lower and higher numbers,
    so the label at the fixed jaw is 1 in Setups 2 and 4-6 and 2 in Setup 3
    (the pair turned over as one stack)."""
    svg = (
        _process_plans.plan_path(STEM).parent / "diagrams" / f"{picture}.svg"
    ).read_text(encoding="utf-8")
    fixed_y = float(_FIXED_JAW.search(svg).group(1))
    labels = {text: float(y) for y, text in _NUMBER_LABEL.findall(svg)}
    assert set(labels) == {"1", "2"}
    nearer = min(labels, key=lambda text: abs(labels[text] - fixed_y))
    assert nearer == at_fixed_jaw


def test_the_plate_is_faced_on_the_1_1_2_pair_above_the_jaws() -> None:
    """#3732, D58: Setup 2 faces the support plate alone on the 6 in set's
    1-1/2 in pair (owner ruling Q-T4), its top over the jaws, so the cutter
    runs off both long edges; on the 1 in pair alone the jaws stood over its
    top and left a proud strip along each. The pair's numbers against the shop's
    vise and the floor are cam.py's (the refusals below)."""
    p = PLAN["parameters"]
    (facing,) = [
        op["instruction"]
        for op in PLAN["setups"][1]["operations"]
        if "face the support plate's top" in op["instruction"]
    ]
    # Each batch saws a new plate (Setup 1) and mills its width: it is faced
    # every batch too, or its strips come back.
    assert facing.startswith("Once per batch")
    assert "the 1-1/2 in pair of the 6 in set, its top above the jaws" in facing
    assert "running off both long edges" in facing
    assert "{{process.support_plate_face_mm:in.3dot}}" in facing
    # The width op before leaves the vise empty (T19: nothing set up there
    # only for this op to take out); this op names its speed, stops the
    # spindle and takes both pairs out before the plate goes back.
    ops = [op["instruction"] for op in PLAN["setups"][1]["operations"]]
    width_op = ops[ops.index(facing) - 1]
    assert "the plate's width" in width_op and "parallels" not in width_op
    assert "set 2800 and start the spindle" in facing
    assert "stop the spindle" in facing and "the 1-1/2 in pair out" in facing
    jaw = SHOP["workholding"]["vise-pm-6"]["jaw_height_mm"]
    assert jaw - p["facing_riser_height_mm"] >= SHOP["limits"]["vise_grip_min_mm"]
    faced_top = p["facing_riser_height_mm"] + p["support_plate_thickness_mm"]
    assert faced_top - p["support_plate_face_mm"] - jaw >= cam_nc.jaw_clearance_min_mm()


def _inches(mm: float) -> str:
    """``mm`` as the sheet prints inches to .01: .39, not 0.39."""
    return f"{round(mm / 25.4 + 1e-9, 2):.2f}".removeprefix("0")


def test_the_plate_edge_is_milled_between_blocks_on_parallels() -> None:
    """Rigidity (owner ruling 2026-11-29, rule T9): the width op stands the
    support plate on edge on the vise bed between two 1-2-3 blocks a side, on
    end, each side's on a 1/2 in pair of the 6 in set (owner ruling
    2026-12-10: the two LMS 1232 sets, four of each height), so its milled
    edge stands .45 over their tops (on the shim pair it was milled about 2.4
    in over the jaws' grip). The op prints the hold and that height; its
    picture draws every block and parallel in the supports' fill."""
    p = PLAN["parameters"]
    (op,) = [
        op
        for op in PLAN["setups"][1]["operations"]
        if "Mill one long edge" in op["instruction"]
    ]
    text = op["instruction_detailed"]
    assert "shim" not in text
    assert p["edge_parallel_mm"] == pytest.approx(0.5 * 25.4)
    assert p["edge_block_height_mm"] == pytest.approx(3 * 25.4)
    assert (
        "a 1/2 in pair of the 6 in set at each jaw; on each pair two 1-2-3 blocks"
        " on end (3 in up, 1 in across the jaws, 2 in along X)"
    ) in text
    assert "on the vise bed between the blocks" in text
    assert "its ends 1 in past the blocks" in text
    over = _inches(
        p["support_plate_width_mm"] - p["edge_parallel_mm"] - p["edge_block_height_mm"]
    )
    assert f"its top {over} over the blocks' tops" in text
    svg = (_process_plans.plan_path(STEM).parent / op["diagram"]["file"]).read_text(
        encoding="utf-8"
    )
    # The section: a block on two parallels at each jaw; the front view: the
    # two front blocks on their parallel.
    assert svg.count('class="fixture-support"') == 9


def test_the_thickness_gate_is_the_flats_tolerance_row() -> None:
    """#3731, D58: Setup 1's thickness gate is the 1/4 x 2 in 1018 flat as
    bought, +.000/-.005 (ASTM A108 Annex A1 Table A1.1: flats over 1-1/2 to
    3 in wide, carbon 0.28 % max; width governs thickness)."""
    p = PLAN["parameters"]
    assert p["blank_thickness_max_mm"] == pytest.approx(p["blank_thickness_in"] * 25.4)
    assert p["blank_thickness_min_mm"] == pytest.approx(
        (p["blank_thickness_in"] - 0.005) * 25.4
    )


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"fork_thickness_mm": 6.2}, "fork_thickness_mm"),
        # The thinnest blank the gate passes must clean up over the fork.
        ({"blank_thickness_min_mm": 6.096}, "does not clean up at the fork's thickness"),
        ({"crown_x_mm": 186.0}, "crown_x_mm"),
        ({"slot_floor_x_mm": 171.0}, "slot_floor_x_mm"),
        # The reamer's tip 0.42 past the far face: its .0070 in chamfer plus
        # the 0.25 margin is 0.428 (cnc.ream-full-diameter).
        ({"ream_past_mm": 0.42}, "full diameter does not reach the far face"),
        ({"saw_arbor_cap_dia_mm": 44.45}, "saw_depth_past_arbor_max_mm"),
        (
            {"saw_arbor_body_dia_mm": 44.45, "saw_depth_past_arbor_max_mm": 11.7},
            "fork slot's deepest limit 14.986 passes the arbor's reach",
        ),
        ({"saw_arbor_screw_head_dia_mm": 31.75}, "not inside the cap"),
        ({"saw_touch_y_mm": -25.0}, "saw_touch_y_mm"),
        ({"fork_touch_z_mm": 6.096}, "fork_touch_z_mm"),
        ({"tab_top_mm": 2.54}, "tab_top_mm"),
        ({"tab_station_7_mm": 162.5}, "tab_station_7_mm"),
        ({"outline_level_mm": 0.889}, "outline_level_mm"),
        ({"web_d_finish_mm": 3.302}, "web_d_finish_mm"),
        ({"slot_mid_x_mm": 172.087}, "slot_mid_x_mm"),
        ({"jaw_start_mm": 20.0}, "jaw_end_mm"),
        # The support plate's milled width (#3652, D44): its middle, under
        # the narrowest pair, onto the moving parallel on the widest, and the
        # width op's grip on edge.
        ({"support_plate_width_mm": 99.06}, "support_plate_width_mm"),
        (
            {
                "support_plate_width_mm": 101.15,
                "support_plate_width_min_mm": 100.9,
                "support_plate_width_max_mm": 101.4,
            },
            "grip the support plate",
        ),
        (
            {
                "support_plate_width_mm": 98.6,
                "support_plate_width_min_mm": 98.4,
                "support_plate_width_max_mm": 98.8,
            },
            "misses the moving parallel",
        ),
        # The shop owns only the 6 in parallels (LMS 1232, owner ruling
        # 2026-12-10): a 15/16 or 9/16 in pair is refused.
        ({"parallel_height_mm": 23.8125}, "process.parallel_height_mm is no pair"),
        ({"edge_parallel_mm": 14.2875}, "process.edge_parallel_mm is no pair"),
        # The width op (rigidity, owner ruling 2026-11-29): the plate on edge
        # between 1-2-3 blocks on end on 1/2 in pairs. Blocks 3 in across
        # overfill the vise's opening; on the 7/8 pairs the jaws grip under a
        # third of a block; 3.5 in blocks reach the end mill's tip; 1.2 in
        # blocks clamp under a third of the plate; blocks on their 2 in side
        # leave a 4.06 sawn edge 1.56 over them; 1.5 in blocks along X leave
        # the plate's ends 1.5 in past.
        ({"edge_block_across_mm": 76.2}, "fit the vise's opening"),
        ({"edge_parallel_mm": 22.225}, "grip the edge blocks less"),
        ({"edge_block_height_mm": 88.9}, "pass clear over the edge blocks"),
        ({"edge_block_height_mm": 30.0}, "clamp less than the shop's fraction"),
        ({"edge_block_height_mm": 50.8}, "more than 1 in over the edge blocks"),
        ({"edge_block_along_mm": 38.1}, "more than 1 in past the edge blocks"),
        # The plate faced alone on the 6 in set's 1-1/2 in pair (#3732, D58,
        # Q-T4): the riser is that pair, the jaws grip the plate the shop's
        # 6 mm, and its faced top stands the 1.0 mm floor over them.
        ({"facing_riser_height_mm": 39.6875}, "process.facing_riser_height_mm"),
        (
            {"facing_riser_height_mm": 41.275},
            "grip the support plate on its parallels less than the shop's minimum",
        ),
        ({"support_plate_face_mm": 5.0}, "faced top does not stand clear"),
        # The blanks' width gate: 1.992 leaves the outer frame 1.38 mm.
        ({"blank_width_min_mm": 50.5968}, "blank 2's frame beside the ring"),
        ({"ring_from_end_mm": 22.0}, "left end by its margin"),
        ({"spot_dia_mm": 2.0}, "under the #49"),
        ({"tab_top_3_x_mm": 142.0}, "off the shank's flanks"),
        # A ring tab cannot be one of the two milled off.
        ({"tab_milled_1": 2}, "not on the shank's flanks"),
        ({"tab_milled_2": 7}, "nonadjacent"),
        (
            {"blank_length_in": 7.36, "blank_length_min_mm": 186.944},
            "right end by its margin",
        ),
        ({"saw_below_max_mm": 25.4}, "saw_below_max_mm"),
        ({"saw_clear_z_mm": 11.35}, "saw_clear_z_mm"),
        ({"saw_below_plate_top_mm": 12.7}, "saw_below_plate_top_mm"),
        (
            {
                "saw_screw_head_stand_max_mm": 5.08,
                "saw_below_max_mm": 17.78,
                "saw_clear_z_mm": 29.13,
            },
            "under the stock top in ch-connecting-rod-06-slot's air proof",
        ),
        (
            {
                "saw_screw_head_stand_max_mm": 1.27,
                "saw_below_max_mm": 13.97,
                "saw_clear_z_mm": 25.32,
            },
            "not the largest the air proof tolerates",
        ),
        ({"saw_arbor_below_nose_mm": 36.0}, "nose-to-cap distance plus the saw"),
        ({"saw_arbor_length_mm": 76.2}, "saw_arbor_length_mm"),
        ({"saw_park_z_mm": 40.61}, "saw_park_z_mm"),
        ({"saw_clamp_preload_kn": 2.0}, "saw_drive_torque_max_nm"),
        ({"saw_screw_engagement_no_saw_mm": 9.0}, "under one screw diameter"),
        # The slot in two steps a level: a step over the drive's reserve.
        (
            {"slot_step_max_mm": 7.5, "slot_step_mm": 7.366, "slot_light_mm": 3.683},
            "takes 13.1 N·m, over the arbor's friction drive",
        ),
        ({"saw_feed_per_min_mm": 365.76}, "not the .001 in/tooth"),
        ({"saw_swept_margin_mm": 0.0508}, "slot_saw_swept_max_mm"),
        (
            {"saw_swept_margin_mm": -0.0127, "slot_saw_swept_max_mm": 1.6891},
            "far tine under its band",
        ),
        ({"slot_rise_mm": 1.0}, "slot_rise_mm"),
        ({"slot_saw_radial_tir_max_mm": 0.6}, "slot_saw_radial_tir_max_mm"),
        ({"saw_axial_reading_per_in_mm": 25.4}, "saw_axial_reading_per_in_mm"),
        ({"slot_saw_axial_nominal_mm": 0.07}, "slot_saw_axial_nominal_mm"),
        ({"slot_light_mm": 7.366}, "slot_light_mm"),
        ({"end_trim_run_past_mm": 0.254}, "thickest blank plus its run-past"),
        ({"end_trim_step_mm": 2.0}, "even step"),
        ({"stop_rod_under_top_min_mm": 2.0}, "stop_rod_top_max_mm"),
        ({"stop_rod_dia_mm": 3.5}, "stop rod's top band"),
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


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # A tab cut through: the hop's lift left at the level below it.
        (
            "outline",
            lambda line: line == "G1 Z2.794 F{feed}",
            lambda line: "G1 Z2.201 F{feed}",
            "outline",
        ),
        # A tab cut run on into the shank's edge.
        (
            "tabs_off",
            lambda line: line.startswith("G1 X"),
            lambda line: "G1 X47.000 Y-21.000 F{feed}",
            "outline",
        ),
        # The first blank's shank band left .012 high at the rough floor.
        (
            "rough_2",
            lambda line: line == "G1 Z5.080 F{plunge}",
            lambda line: "G1 Z5.380 F{plunge}",
            "cleared",
        ),
        # The fork's face not skimmed.
        (
            "rough_2",
            lambda line: line == "G1 Z6.096 F{feed}",
            lambda line: "G1 Z6.350 F{feed}",
            "cleared",
        ),
        # The #49 stopped short of face D.
        (
            "pin_drill",
            lambda line: line == "G1 Z-1.057 F{feed}",
            lambda line: "G1 Z0.500 F{feed}",
            "holes",
        ),
        # The reamer rapided out of the hole.
        (
            "pin_ream",
            lambda line: line == "G1 Z7.096 F{feed}",
            lambda line: "G0 Z7.096",
            "feed_out",
        ),
        # The saw's first pass below the near tine's wall.
        (
            "slot",
            lambda line: line == "G1 Z1.702 F{feed}",
            lambda line: "G1 Z1.400 F{feed}",
            "depth",
        ),
        # The saw's deepest pass started over the load instead of beside it:
        # the saw comes down flat onto the blanks.
        (
            "slot",
            lambda line: line.startswith("G0 X207.012 Y"),
            lambda line: "G0 X207.012 Y-30.000",
            "keep_out",
        ),
        # The end trim's first pass skipped: the crown pass takes the whole
        # excess, past the measured width.
        (
            "end_trim",
            lambda line: line == "G0 X194.755 Y-110.490",
            lambda line: "G0 X193.169 Y-110.490",
            "passes",
        ),
        # The end trim run deeper than its declared depth.
        (
            "end_trim",
            lambda line: line == "G1 Z-0.250 F{feed}",
            lambda line: "G1 Z-0.500 F{feed}",
            "depth",
        ),
        # The first bore's finish lap left at the last rough level: the bores
        # share 05-finish-2's T1 section with the finish, and the outline
        # check still sees them.
        (
            "bore",
            lambda line: line == "G1 Z0.635 F{feed}",
            lambda line: "G1 Z1.397 F{feed}",
            "outline",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(ctx, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}

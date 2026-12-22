"""The top frame's traveler and CAM recipe agree with its model.

``cad/process/fr_top_frame/plan.toml`` is a prechips ``flat_bar`` adapter
plan for nine pieces milled, welded and milled again as one frame; ``cam.py``
writes every path itself. Its ``context`` runs here on the drawing's
requirement manifest with no FreeCAD and no SolidWorks, and refuses any plan
number that disagrees with the model. The posted programs are stood in for by
the recipe's own section lines under the grbl post's tool-change block, so
every check the recipe declares runs on them, and seeded faults show the
checks catch what they guard.
"""

from __future__ import annotations

import copy
import math
import re
import tomllib
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

import _cam_programs
import _gcode
import _process_plans
import _shop_equipment
import cam_nc
import export_features

STEM = "fr_top_frame"
SHOP = _process_plans.load_shop()
PLAN_TEXT = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
PLAN = tomllib.loads(PLAN_TEXT)
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "frame.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block and its operations' lines; a manual program is its
    own G-code."""
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for name, sections in RECIPE.PROGRAMS:
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        if isinstance(sections[0], str):
            manual = ctx["manual"][sections[0]]
            text += ["M5", f"M6 T{manual['tool']}", *manual["gcode"]]
            (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")
            continue
        previous = None
        for keys in sections:
            job = jobs[keys[0]]
            number = ctx["numbers"][job["tool"]]
            if previous != (number, job["rpm"]):
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                    f"M6 T{number}",
                    f"M3 S{job['rpm']:g}",
                ]
            previous = (number, job["rpm"])
            for key in keys:
                text += [
                    line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}", wide=f"{job['wide'] or 0.0:.3f}")
                    for line in lines_of[key]
                ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path, program: str | None = None) -> list:
    checks = [check for check in RECIPE.expectations(ctx) if program is None or check[0].split("@")[0] == program]
    return cam_nc.verify(checks, out)


def test_plan_binds_the_frame_from_its_feature_export() -> None:
    assert PLAN["cad"] == {
        "file": f"../../out/features/{STEM}/features.toml",
        "adapter": "flat_bar",
        "part": "fr-top-frame",
    }
    assert set(re.findall(r"\{\{process\.(\w+)", PLAN_TEXT)) <= set(PLAN["parameters"])


def test_context_numbers_the_tools_in_the_plans_order(ctx) -> None:
    assert ctx["numbers"] == {tool: n for n, tool in enumerate(RECIPE.CAM_TOOLS, start=1)}
    assert set(RECIPE.CAM_TOOLS) <= {t["id"] for t in PLAN["tools"]}


def test_each_ops_first_tool_change_names_its_own_tool(ctx) -> None:
    """An op that prints `M6 T<n>` first names the recipe's number for the
    op's own tool: a renumbered tool list or a wrong number fails here."""
    for setup in PLAN["setups"]:
        for op in setup.get("operations", []):
            spans = [n for n in re.findall(r"`M6 T(\d+)`", op.get("instruction", "")) if n != "99"]
            if spans and op.get("tool") in ctx["numbers"]:
                assert int(spans[0]) == ctx["numbers"][op["tool"]], op["instruction"]


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []


def test_every_clamping_stays_inside_the_mills_reach(ctx, tmp_path) -> None:
    """#4225/#4238: each table clamping's files and probe touches inside the
    mill's travel and the spindle's Y reach on the table, clear of the column's
    bracket. Zeroing Setup 17 on the pocket's near end wall, or the frame
    13 mm further back, is refused."""
    _post(ctx, tmp_path)
    travel = SHOP["machines"]["pm-30mv"]["travel_mm"]
    assert cam_nc.travel_findings(tmp_path, ctx["clampings"], travel) == []
    (rear,) = [c for c in ctx["clampings"] if c["name"] == "16 rear half"]
    near_wall = {**rear, "reach": {"y": [*rear["reach"]["y"], -max(rear["reach"]["y"][:2])]}}
    assert cam_nc.travel_findings(tmp_path, [near_wall], travel)
    back = {**rear, "table_y0_mm": rear["table_y0_mm"] + 13.0, "rear_mm": rear["rear_mm"] + 13.0}
    assert cam_nc.travel_findings(tmp_path, [back], travel)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("preweld_height_mm", 40.0),
        ("east_preweld_height_mm", 45.0),
        ("east_trim_mm", 4.0),
        ("slot_depth_mm", 11.0),
        ("set_axis_from_pre_weld_top_mm", 19.0),
        ("boss_cross_from_top_mm", 23.0),
        ("pin_from_pre_weld_top_mm", 21.0),
        ("pin_from_inner_mm", 16.0),
        ("frame_jog_lo_mm", 6.35),
        ("frame_jog_hi_mm", 135.0),
        ("frame_pocket_half_mm", 68.0),
    ],
)
def test_a_plan_number_off_the_model_is_refused(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=f"process.{key}"):
        _context(plan)


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the last line of operation ``key`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    index = max(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


def _deepest_feed(ctx: dict, key: str) -> float:
    lines = next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)
    return min(float(m[1]) for line in lines if line.startswith("G1") for m in [re.search(r"Z(-?[\d.]+)", line)] if m)


@pytest.mark.parametrize(
    ("program", "key"),
    [
        # The knockout from the ream point stopped short of the meeting plane.
        ("fr-top-frame-20-under-rear", "knockout_rear"),
        # The knockout from the top stopped short: the halves would not meet.
        ("fr-top-frame-22-top-rear", "ko_top_rear"),
        # The boss's #21 short of breaking out through its far wall (Q64 A).
        ("fr-top-frame-13-boss-cross", "boss_tapdrill"),
        # The side rail's pin hole short of its .50 at full diameter.
        ("fr-top-frame-15-side-rail-pin", "pin_drill"),
    ],
)
def test_a_short_hole_is_caught(ctx, tmp_path, program, key) -> None:
    deepest = _deepest_feed(ctx, key)
    seeded = _seed(
        ctx,
        key,
        lambda line: line.startswith("G1") and f"Z{deepest:.3f}" in line,
        lambda line: line.replace(f"Z{deepest:.3f}", f"Z{deepest + 2.0:.3f}"),
    )
    _post(seeded, tmp_path)
    assert "holes" in {finding.check for finding in _findings(seeded, tmp_path, program)}


def test_a_rapid_into_the_rail_tops_is_caught(ctx, tmp_path) -> None:
    deepest = _deepest_feed(ctx, "bars_face")
    seeded = _seed(
        ctx,
        "bars_face",
        lambda line: line.startswith("G1") and f"Z{deepest:.3f}" in line and "X" not in line and "Y" not in line,
        lambda line: "G0 " + line[3:],
    )
    _post(seeded, tmp_path)
    found = {finding.check for finding in _findings(seeded, tmp_path, "fr-top-frame-01-bars-top")}
    assert found & {"rapid", "rapids_clear"}, found


@pytest.mark.parametrize(
    ("key", "value"),
    [
        # The rod's top over the 33/64 bore's bottom: its tip falls in the bore.
        ("stop_rod_top_max_mm", 5.0),
        # The rod's underside below the boss's Ø: its tip misses the end face.
        ("stop_rod_top_min_mm", -1.5),
    ],
)
def test_a_stop_rod_band_off_the_boss_end_face_is_refused(key, value) -> None:
    """Setup 12's B2-B4 take X0 on the work stop's rod: a band that puts its
    tip off the end face (into the bore, or under the Ø) is refused."""
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match="stop rod"):
        _context(plan)


def test_a_drill_under_the_work_stop_rod_is_caught(ctx, tmp_path) -> None:
    """The rod B1 sets lies left of X0 under the axis for files 12 and 13:
    the #21 plunged there instead of at its station meets it."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == "boss_tapdrill")
    lines[:] = [line.replace("X24.384", "X-6.000") for line in lines]
    _post(seeded, tmp_path)
    found = _findings(seeded, tmp_path, "fr-top-frame-13-boss-cross")
    assert any(f.check == "keep_out" and "work stop's rod" in f.detail for f in found), found


def _checks_of(ctx: dict, out: Path, program: str) -> set[str]:
    _post(ctx, out)
    return {finding.check for finding in _findings(ctx, out, program)}


def test_file_11_cutting_past_the_parallels_drops_the_turned_crossbar(ctx, tmp_path) -> None:
    """Codjiflo round 5: run 1's side waste cut out past the 6 in
    parallels' ends, so after the turn CB seated .661 low and run 2 left side
    2 oversize. One more row out at the parallels' end is caught."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == "crossbar_side")
    side_z = PLAN["parameters"]["crossbar_blank_width_mm"] / 2 + FEATURES["features"]["crossbar"]["width_nominal"] / 2
    lines[-1:-1] = ["G0 X76.000 Y10.000", "G1 Z{:.3f} F{{plunge}}".format(side_z), "G1 Y-50.000 F{feed}", "G0 Z76.200"]
    assert "support" in _checks_of(seeded, tmp_path, "fr-top-frame-11-crossbar-side")


def test_file_11_levels_deeper_than_the_plan_declares_are_caught(ctx, tmp_path) -> None:
    """#4750: file 11 took the side waste in .0944 levels against the .085 its
    cut declares. Those levels, put back, fail the engagement check."""
    p = PLAN["parameters"]
    top = p["crossbar_blank_width_mm"]
    side_z = top / 2 + FEATURES["features"]["crossbar"]["width_nominal"] / 2
    declared = next(cut["axial_doc_mm"] for setup in PLAN["setups"] for op in setup.get("operations", ())
                    for cut in op.get("milling_cuts", ()) if cut["name"] == "crossbar side")
    now, old = RECIPE._levels(top, side_z, declared), RECIPE._levels(top, side_z, 2.54)
    assert len(old) < len(now) and top - old[0] > declared
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == "crossbar_side")
    moved = {f"Z{a:.3f}": f"Z{b:.3f}" for a, b in zip(now, [*old, *[side_z] * (len(now) - len(old))])}
    lines[:] = [re.sub(r"Z[\d.]+", lambda m: moved.get(m[0], m[0]), line) for line in lines]
    _post(seeded, tmp_path)
    found = [f.detail for f in _findings(seeded, tmp_path, "fr-top-frame-11-crossbar-side") if f.check == "engagement"]
    assert any("over every declared cut" in d for d in found), found[:3]


def test_a_finish_facing_row_as_deep_as_the_sockets_is_caught(ctx, tmp_path) -> None:
    """File 22 faces at .020 and finishes the sockets .25 deep in one
    operation: the sockets' depth does not cover a facing row, a level's
    first full-width one or a later one."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if job["label"] == "top rear")
    face = next(line for line in lines if line.startswith("G1 Z")).split()[1]  # the first row's plunge
    lines[:] = [line.replace(face, f"Z{float(face[1:]) - 2.0:.3f}") for line in lines]
    _post(seeded, tmp_path)
    found = [f.detail for f in _findings(seeded, tmp_path, "fr-top-frame-22-top-rear") if f.check == "engagement"]
    widths = [float(d.split(" deep x ")[1].split()[0]) for d in found if "over every declared cut" in d]
    assert max(widths, default=0.0) > 12.0, found[:3]
    assert any(4.0 < w < 6.0 for w in widths), widths


def test_only_a_named_lead_in_may_step_wide_into_a_deep_wall(ctx, tmp_path) -> None:
    """File 22's step into the recess wall is .508 long, 5.48 deep and wider
    than any cut that deep: allowed where the recipe names it, nowhere else."""
    _post(ctx, tmp_path)
    program = "fr-top-frame-22-top-rear"
    unnamed = [[name, check, {k: v for k, v in kwargs.items() if k != "lead_ins"}]
               for name, check, kwargs in RECIPE.expectations(ctx) if name.startswith(program) and check == "engagement"]
    found = [f.detail for f in cam_nc.verify(unnamed, tmp_path)]
    assert found and all("over every declared cut" in d for d in found), found[:3]


@pytest.mark.parametrize("program", [
    "fr-top-frame-01-bars-top", "fr-top-frame-05-side-rails-top", "fr-top-frame-08-east-hub",
    "fr-top-frame-11-crossbar-side", "fr-top-frame-16-rough-under-rear", "fr-top-frame-19-rough-top-front",
    "fr-top-frame-20-under-rear", "fr-top-frame-23-top-front",
])
def test_a_pass_wider_than_declared_at_the_side_feed_is_caught(ctx, tmp_path, program) -> None:
    """#4750: these files ran a level's first row and the links between rows
    wider than their cut declares, at the side-milling feed."""
    seeded = copy.deepcopy(ctx)
    names = {op for keys in dict(RECIPE.PROGRAMS)[program] for op in keys}
    slowed = 0
    for lines in (op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] in names):
        slowed += sum("F{wide}" in line for line in lines)
        lines[:] = [line.replace("F{wide}", "F{feed}") for line in lines]
    assert slowed
    _post(seeded, tmp_path)
    found = [f.detail for f in _findings(seeded, tmp_path, program) if f.check == "engagement"]
    assert any(" radial > " in d for d in found), found[:3]


def test_file_14_crossing_its_clamps_below_their_tops_is_caught(ctx, tmp_path) -> None:
    """Codjiflo round 5: file 14 (12 then) crossed from one end to the other
    under Setup 13's clamp tops."""
    p = PLAN["parameters"]
    hpw = p["preweld_height_mm"]
    high, low = f"Z{hpw + p['clamp_top_mm'] + RECIPE.CLEAR_MM:.3f}", f"Z{hpw + RECIPE.TABLE_CLEAR_MM:.3f}"
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == "crossbar_ends")
    assert sum(high in line for line in lines) >= 3
    lines[:] = [line.replace(high, low) for line in lines]
    assert "fixture" in _checks_of(seeded, tmp_path, "fr-top-frame-14-crossbar-ends")


def test_file_14s_rows_stepping_in_along_the_gussets_are_caught(ctx, tmp_path) -> None:
    """Codjiflo round 6 (P1): file 14's rows (12's then) stepped in from each end along
    the 45° gussets, each reaching nearer the middle than the one before
    into waste file 11 left: the 3/8 met about 9 of its 9.5 mm against the
    plan's 3.81, and after each hop over the crossbar dropped 3.13 into
    uncut waste. Those rows (83a7115f70's) fail the engagement check."""
    p, fe = PLAN["parameters"], FEATURES["features"]
    cb = fe["crossbar"]
    r = next(job for job in ctx["jobs"] if job["ops"][0][0] == "crossbar_ends")["dia"] / 2
    hpw, bar_half = p["preweld_height_mm"], cb["width_nominal"] / 2
    rail_inner = fe["sockets"]["at"][2] - fe["rails"]["flange_width_nominal"] / 2
    gusset_z0, tongue_end = rail_inner - cb["gusset_nominal"], rail_inner + cb["tongue_ref"]
    shapes = [("box", -rail_inner, rail_inner, -bar_half, bar_half, hpw)]
    for s in (1.0, -1.0):
        shapes.append(("box", *sorted((s * rail_inner, s * tongue_end)), -bar_half, bar_half,
                       p["underside_allowance_mm"] + fe["rails"]["pocket_nominal"]))
        shapes += [RECIPE._poly([(s * gusset_z0, t * bar_half), (s * rail_inner, t * bar_half),
                                 (s * rail_inner, t * (bar_half + cb["gusset_nominal"]))], hpw) for t in (1.0, -1.0)]
    run = p["crossbar_blank_width_mm"] / 2 + r + RECIPE.APPROACH_MM
    old: list[str] = []
    for s in (1.0, -1.0):
        rows = RECIPE._rows(gusset_z0 - r, p["crossbar_blank_length_mm"] / 2 + r - p["face_overhang_mm"], p["end_stepover_mm"],
                            RECIPE._walls(shapes, r, 0))
        old += RECIPE._drop_raster(shapes, -run, run, [s * x for x in reversed(rows)],
                                   RECIPE._levels(hpw, -p["through_mm"], p["end_level_max_mm"]), r, hpw,
                                   hpw + p["clamp_top_mm"] + RECIPE.CLEAR_MM, along="Y")
    seeded = copy.deepcopy(ctx)
    next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == "crossbar_ends")[:] = old
    _post(seeded, tmp_path)
    found = [f.detail for f in _findings(seeded, tmp_path, "fr-top-frame-14-crossbar-ends") if f.check == "engagement"]
    assert any(" radial > " in d for d in found), found[:3]
    assert any("plunges" in d for d in found), found[:3]


def test_setup_17s_studs_inside_the_rows_reach_are_caught(tmp_path) -> None:
    """Codjiflo round 5: the underside rows run .88 past the side rails
    onto the cut half's clamps; studs where the old pictures drew them
    (about an inch out) stand in the cutter's way."""
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["frame_clamp_stud_out_mm"] = 24.2
    seeded = _context(plan)
    for program in ("fr-top-frame-16-rough-under-rear", "fr-top-frame-20-under-rear"):
        assert "fixture" in _checks_of(seeded, tmp_path, program), program


def test_the_knockout_halves_overlap_and_each_stays_a_twist_drill_hole(ctx) -> None:
    """File 20's half from the ream point and file 22's from the top pass
    each other, and neither is deeper than ten #51 diameters."""
    p = PLAN["parameters"]
    height = FEATURES["features"]["underside"]["grip_nominal"]
    ream_bottom_from_a = p["ream_depth_mm"] + p["ream_lead_mm"]
    d51 = next(t for t in PLAN["tools"] if t["id"] == "drill-51")["ref"]
    dia = SHOP["tools"][d51]["diameter_mm"]
    point = dia / 2 / math.tan(math.radians(59.0))  # a 118° point
    under_tip = _deepest_feed(ctx, "knockout_rear")  # Z from the top face's rest plane
    top_tip = _deepest_feed(ctx, "ko_top_rear")  # Z from A
    fa = p["finish_allowance_mm"]
    under_full_from_top_face = under_tip + point - fa
    top_full_from_a = top_tip + point
    assert (height - top_full_from_a) - under_full_from_top_face >= 2 * p["half_overlap_mm"] - 1e-3
    assert (height - ream_bottom_from_a - under_full_from_top_face) / dia <= 10
    assert (height - top_full_from_a) / dia <= 10


def test_op_480_checks_the_j2_chamfers_the_corner_checks_charge() -> None:
    """The drawing's slot-wall R.25 MAX and tongue-root R.19 MAX meet the
    tongue's and the slot mouth's chamfers (fr_top_frame_corners C-01,
    C-02); the traveler breaks them and accepts each leg from the least the
    checks charge."""
    import fr_top_frame_corners as corners

    prep = next(
        setup for setup in PLAN["setups"] if setup.get("diagram", {}).get("file") == "diagrams/prep-file.svg"
    )
    chamfers = prep["operations"][0]
    least = sorted(check["band_mm"][0] for check in chamfers["gauge_checks"])
    assert least == pytest.approx(
        sorted((corners.SLOT_MOUTH_CHAMFER_MIN, corners.TONGUE_TOP_CHAMFER_MIN))
    )
    assert "tongues' top edges .20 × 45°" in chamfers["instruction"]
    assert "mouths .17 × 45°" in chamfers["instruction"]
    # The filing of every cutter corner to R.040 is gone with the drawing's
    # per-kind limits (Q68 (a)).
    assert not any("smooth file" in op.get("instruction", "") for op in prep["operations"])


# --- the holds and the rest material, by number (#4198 round 4) ---------------
#
# Each setup's pieces as held, from the feature export and the plan: the
# jacks' gaps, the faces the vise bears on, the widths the holds and the
# pictures state, and what each ball pass meets where the 1/2 in end mill
# left its corners.


def _param(value):
    """A plan field, its ``{{process.<key>}}`` binding resolved."""
    if isinstance(value, str):
        return PLAN["parameters"][re.fullmatch(r"\{\{process\.(\w+)\}\}", value)[1]]
    return value


def _setup(files: str) -> dict:
    return next(setup for setup in PLAN["setups"] if f"({files})" in setup["title"])


def _pieces() -> dict[str, float]:
    """The pieces' sections (mm)."""
    fe, p = FEATURES["features"], PLAN["parameters"]
    rails, west, east = fe["rails"], fe["west_rail"], fe["east_rail"]
    hpw = p["preweld_height_mm"]
    top_y = fe["top"]["plane"]["value"]
    boss_top_y = fe["boss_tops"]["plane"]["value"]
    return {
        "hpw": hpw,
        "east_pw": p["east_preweld_height_mm"],
        "flange_pw": hpw - p["underside_allowance_mm"] - rails["pocket_nominal"],
        "rail_w": rails["flange_width_nominal"],
        "rebate_rail": (rails["flange_width_nominal"] - rails["web_nominal"]) / 2,
        "rebate_side": (west["flange_width_nominal"] - west["web_nominal"]) / 2,
        "web": west["web_nominal"],
        "side_w": west["flange_width_nominal"],
        "west_w": p["west_blank_width_mm"],
        "east_w": p["east_blank_width_mm"],
        "east_face": p["east_blank_width_mm"] - p["east_trim_mm"],
        "east_boss": east["extent_x"][1] - east["extent_x"][0],
        "from_inner": east["extent_x"][1] - fe["gooseneck"]["at"][0],
        "hub_r": fe["hub"]["dia_nominal"] / 2,
        "boss_r": fe["boss_pieces"]["bar_dia"] / 2,
        "cb_w": p["crossbar_blank_width_mm"],
        "cb_web": fe["crossbar"]["web_nominal"],
        "bar_h": p["bar_height_mm"],
        "boss_top_proud": boss_top_y - top_y,
        "boss_bottom_proud": (top_y - fe["underside"]["grip_nominal"]) - (boss_top_y - fe["boss_tops"]["overall_ref"]),
    }


def _range_mm(record: dict) -> tuple[float, float]:
    if "range_mm" in record:
        return tuple(record["range_mm"])
    return tuple(v * 25.4 for v in record["range_in"])


def test_the_gooseneck_ties_the_halves_zeros_where_both_clampings_read_it(ctx) -> None:
    """No clamping after the turn reaches both E holes, so the front zero is
    checked on the gooseneck, read in both Setup 20 clampings: Op 900 prints
    where it lies in the rear's turned frame, and the front's reading is its
    negation, so the two readings add to the front zero's offset. Both lie
    inside the reach the column leaves (files 22 and 23 never go below
    Y-.25)."""
    lines = next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == "gooseneck_drill")
    x, y = (float(v) for v in re.search(r"X(-?[\d.]+) Y(-?[\d.]+)", next(line for line in lines if " X" in line)).groups())
    rear, front = (-x, y), (x, -y)  # file 20's frame turned end for end and rolled over (22), rolled over (23)
    numbers = _process_plans.ref_numbers(PLAN)
    setup = _setup("files 22, 23")
    texts = [
        _process_plans.bind_ref_tokens(op.get("inspection", "") + op.get("instruction", ""), numbers)
        for op in setup["operations"]
    ]
    rear_op = next(t for t in texts if "Gooseneck middle X" in t)
    assert rear[0] == pytest.approx(PLAN["parameters"]["socket_x_in"] * 25.4, abs=0.01)
    assert f"Gooseneck middle X {{{{process.socket_x_in:.4dot}}}}, Y {rear[1] / 25.4:.4f}".replace("Y 0.", "Y .") in rear_op
    tie = next(t for t in texts if "e_X = <this middle's X + Op 900's X>" in t)
    assert "e_Y = <this middle's Y + Op 900's Y>" in tie and "within .005" in tie
    assert front[1] / 25.4 > -0.25 and rear[1] / 25.4 > -0.25


def test_the_quill_collar_and_column_the_checks_use_are_the_mills_record() -> None:
    """The fixture check's quill collar and the column check's cover stand
    where machines.toml records them on the PM-30MV (its measured collar,
    owner 2026-12-07; the maker's 7-1/2 to the column), so a corrected
    record cannot leave the checks on the old figure."""
    mill = _shop_equipment.load()["machines"]["pm-30mv"]
    assert RECIPE.QUILL_COLLAR_RADIUS_MM == pytest.approx(mill["quill_collar_od_in"] * 25.4 / 2)
    assert RECIPE.QUILL_COLLAR_OVER_NOSE_MM == pytest.approx(mill["quill_collar_underside_over_nose_in"] * 25.4)
    assert RECIPE.COLUMN_COVER_IN == pytest.approx(mill["column_cover_behind_spindle_in"])


def test_every_jack_reaches_what_it_holds_up() -> None:
    """Each jack's gap, from what it stands on to the face it holds up, lies
    in its range. Round 4: Setup 10's small screw jacks stood on the vise bed
    under webs .875 up (the 1/2 parallels and the side rails' .375 rebate),
    and they close to .906."""
    fixtures = _shop_equipment.load()["fixtures"]
    small = _range_mm(fixtures["screw-jacks-hhip-3901-0076"])
    screw = _range_mm(fixtures["jack-screw-set-hhip-3900-0266"])
    machinists = _range_mm(fixtures["machinists-jack-hhip-3900-0070"])
    s, p = _pieces(), PLAN["parameters"]
    flat, on_end = p["block_height_mm"], p["frame_block_height_mm"]
    outer = _setup("files 09, 10")
    web_gap = _param(outer["vise_hold"]["parallel_height_mm"]) + s["rebate_side"]
    gaps = {
        "Setups 3-5: a jack screw on a block lying flat, under a rail": (
            p["vise_bed_height_mm"] + p["parallel_height_mm"] - flat, screw),
        "Setup 10: a small screw jack on the vise bed, under a web": (web_gap, small),
        "Setup 13: a small screw jack under the crossbar's end": (flat, small),
        "Setups 17, 19: a jack screw under a boss's top rim": (on_end - s["boss_top_proud"], screw),
        "Setups 17-20: a jack screw under a rail": (on_end, screw),
        "Setup 18: a jack screw under a boss's bottom rim": (
            on_end - s["boss_bottom_proud"] + p["finish_allowance_mm"], screw),
        "Setup 20: a jack screw under a boss's bottom rim": (on_end - s["boss_bottom_proud"], screw),
        "Setups 17-20: the machinist's jack under the crossbar": (on_end, machinists),
    }
    assert {k: round(g, 3) for k, (g, (lo, hi)) in gaps.items() if not lo - 1e-6 <= g <= hi + 1e-6} == {}
    printed = re.search(r"each web's underside is (\d*\.\d+) above the bed", outer["holding"])
    assert printed and float(printed[1]) == round(web_gap / 25.4, 2)


def _bearing(a: list, b: list, grip: float) -> float:
    """The height over which two faces meet inside the jaws' grip, each face
    its solid bands (low, high) above the parallels."""
    edges = sorted({0.0, grip, *(v for band in (*a, *b) for v in band if 0.0 < v < grip)})

    def solid(bands: list, z: float) -> bool:
        return any(lo <= z <= hi for lo, hi in bands)

    return sum(hi - lo for lo, hi in zip(edges, edges[1:]) if solid(a, (lo + hi) / 2) and solid(b, (lo + hi) / 2))


def test_each_vise_hold_bears_on_solid_faces() -> None:
    """Every face the vise squeezes meets its neighbour (a jaw or the next
    piece) over at least the shop's least grip, counting only the metal left
    when the setup's files end: a rebate bears nothing, nor does the side
    rails' .010 lip; the hub's rib and barrel count though they are short.
    Round 4: Setup 8 squeezed WEST tops up, 2.21 of its flange in the jaws
    over its inner rebate."""
    s = _pieces()
    jaw_height = SHOP["workholding"]["vise-pm-6"]["jaw_height_mm"]
    least = SHOP["limits"]["vise_grip_min_mm"]
    down = re.search(r"\btops? down\b", _setup("file 07")["holding"], re.IGNORECASE) is not None

    def full(height: float) -> list:
        return [(0.0, height)]

    flange = [(0.0, s["flange_pw"])]
    rib = full(s["east_pw"])
    e_inner = flange if down else [(0.0, s["east_pw"] - s["hpw"]), (s["east_pw"] - s["flange_pw"], s["east_pw"])]
    w_inner = flange if down else [(s["hpw"] - s["flange_pw"], s["hpw"])]
    holds = {
        "file 01": [("CB", full(s["hpw"])), ("CB | R1", full(s["hpw"])), ("R1 | R2", full(s["hpw"])), ("R2", full(s["hpw"]))],
        "files 02 and 03": [
            ("R2's top", full(s["rail_w"])),
            ("the undersides", [(s["rebate_rail"], s["rail_w"] - s["rebate_rail"])]),
            ("R1's top", full(s["rail_w"])),
        ],
        "file 04": [("a side", flange), ("the other side", flange)],
        "file 05": [("EAST", full(s["east_pw"])), ("EAST | WEST", full(s["hpw"])), ("WEST", full(s["hpw"]))],
        "file 06": [
            ("WEST's top", full(s["west_w"])),
            ("the undersides", full(s["west_w"] - s["rebate_side"])),
            ("EAST's top", full(s["east_face"])),
        ],
        "file 07": [("EAST's inner side", e_inner + rib), ("EAST | WEST's inner side", w_inner), ("WEST's outer side", full(s["hpw"]))],
        "file 08": [("EAST's inner side", flange + rib), ("EAST's outer side", full(s["hpw"]))],
        "files 09, 10": [
            ("WEST's top", full(s["side_w"])),
            ("WEST's web end | EAST's hub", [(s["rebate_side"], s["rebate_side"] + s["web"])]),
            ("EAST's top", full(s["side_w"])),
        ],
        "file 11, twice": [("CB's top", full(s["cb_w"])), ("CB's web", [((s["cb_w"] - s["cb_web"]) / 2, (s["cb_w"] + s["cb_web"]) / 2)])],
    }
    # Between pieces each band list is the narrower face (the other is whole);
    # the second interface of files 09 and 10 meets EAST's hub barrel.
    hub = [(s["from_inner"] - s["hub_r"], s["from_inner"] + s["hub_r"])]
    short = {}
    for files, faces in holds.items():
        grip = jaw_height - _param(_setup(files)["vise_hold"]["parallel_height_mm"])
        for name, bands in faces:
            other = hub if files == "files 09, 10" and "hub" in name else full(grip)
            if (bearing := _bearing(bands, other, grip)) < least:
                short[f"{files}: {name}"] = round(bearing, 3)
    assert short == {}


def test_each_vise_hold_states_the_pieces_as_held(ctx) -> None:
    """The width across the jaws and the height above the parallels each
    hold states (vise_hold, envelope) are the pieces' as that setup holds
    them, and its deepest cut is no higher than its files' deepest point
    (or the parallels' top, for a cut through). Round 4: Setup 8 still said
    the blanks' 88.9 after file 06 faced EAST's inner side."""
    s = _pieces()
    held = {
        "file 01": (s["cb_w"] + 2 * s["rail_w"], s["bar_h"]),
        "files 02 and 03": (2 * s["hpw"], s["rail_w"]),
        "file 04": (s["rail_w"], s["hpw"]),
        "file 05": (s["east_w"] + s["west_w"], s["bar_h"]),
        "file 06": (s["hpw"] + s["east_pw"], s["east_w"]),
        "file 07": (s["east_face"] + s["west_w"], s["east_pw"]),
        "file 08": (s["east_face"], s["east_pw"]),
        "files 09, 10": (s["hpw"] + s["east_pw"], s["east_face"]),
        "file 11, twice": (s["hpw"], s["cb_w"]),
    }
    deepest = {}
    for program, check, kwargs in RECIPE.expectations(ctx):
        if check == "depth":
            deepest[re.match(r"fr-top-frame-(\d+)-", program)[1]] = kwargs["z_min"]
    stated = {}
    for files, (across, height) in held.items():
        setup = _setup(files)
        hold, envelope = setup["vise_hold"], setup["envelope"]
        got = [_param(hold["across_jaws_mm"]), _param(envelope["y_span_mm"][0]),
               _param(hold["part_height_mm"]), _param(envelope["work_top_mm"][-1])]
        if not all(math.isclose(g, w, abs_tol=0.01) for g, w in zip(got, (across, across, height, height))):
            stated[files] = got
        lowest = max(0.0, min(deepest[n] for n in re.findall(r"\d\d", files) if n in deepest))
        floor = (sum(_param(v) for v in envelope["deepest_cut_mm"])
                 - _param(hold["parallel_height_mm"]) - PLAN["parameters"]["vise_bed_height_mm"])
        if floor > lowest + 0.01:
            stated[f"{files}: deepest cut"] = (round(floor, 3), round(lowest, 3))
    assert stated == {}


def test_the_vise_comes_off_once_and_the_files_run_in_order() -> None:
    """Owner ruling 2026-12-21 (#4726): the bosses are drilled while the vise
    still stands from Setup 3, so no vise setup follows one with the vise
    off (it would need the vise back on and indicated again). The files run
    in their numbers' order, the crossbar's ends (14) after its sides (11)."""
    mill = [s for s in PLAN["setups"] if s.get("machine_ref") == "pm-30mv"]
    on = ["6 in vise" in s["machine"] for s in mill]
    assert on == sorted(on, reverse=True) and True in on and False in on
    runs = [
        program
        for setup in PLAN["setups"]
        for op in setup.get("operations", ())
        for program in re.findall(r"\bRun (fr-top-frame-\d\d-[a-z0-9-]+)", op.get("instruction", ""))
    ]
    assert list(dict.fromkeys(runs)) == [program for program, _ops in RECIPE.PROGRAMS]


def test_every_mill_vise_setup_declares_a_structured_vise_hold(ctx) -> None:
    """Every PM 6 in vise setup in the plan is screened by vise_holding
    (#4265), including Setup 12 (boss cross holes on 3/4 in parallels)."""
    vise_setups = [
        setup for setup in PLAN["setups"] if "6 in vise" in setup.get("machine", "")
    ]
    assert len(vise_setups) == 10
    assert [s["title"] for s in vise_setups if not isinstance(s.get("vise_hold"), dict)] == []
    s, p = _pieces(), PLAN["parameters"]
    setup = _setup("files 12, 13")
    hold, envelope = setup["vise_hold"], setup["envelope"]
    vise = SHOP["workholding"]["vise-pm-6"]
    boss_dia = 2 * s["boss_r"]
    assert hold["vise"] == "vise-pm-6"
    assert _param(hold["across_jaws_mm"]) == pytest.approx(boss_dia, abs=0.01)
    assert _param(hold["part_height_mm"]) == pytest.approx(boss_dia, abs=0.01)
    assert _param(hold["along_jaws_mm"]) == pytest.approx(p["boss_faced_length_mm"], abs=0.01)
    assert _param(hold["parallel_height_mm"]) == pytest.approx(p["boss_parallel_height_mm"], abs=0.01)
    assert hold["overhang_mm"][0] == pytest.approx(
        (p["boss_faced_length_mm"] - vise["jaw_width_mm"]) / 2, abs=0.01
    )
    assert hold["overhang_mm"][1] == "rest"
    assert hold["jaw_offset"] == "centred"
    assert (hold["fixed_jaw_face"], hold["moving_jaw_face"], hold["moving_jaw_contact"]) == (
        "as_bought", "as_bought", "flat",
    )
    # The cylinder seats on the 1/8 in parallels' inner edges: its equator stays
    # below the jaw tops, its bottom and #21 drill breakout stay clear of the bed.
    par, par_t = p["boss_parallel_height_mm"], RECIPE.PARALLEL_THICKNESS_MM
    axis_over_bed = par + math.sqrt(s["boss_r"] ** 2 - (s["boss_r"] - par_t) ** 2)
    assert axis_over_bed < vise["jaw_height_mm"]
    assert axis_over_bed - s["boss_r"] > 0.0
    assert _param(envelope["work_top_mm"][-1]) == pytest.approx(axis_over_bed + s["boss_r"], abs=0.01)
    depth_13 = next(
        kwargs["z_min"]
        for program, check, kwargs in RECIPE.expectations(ctx)
        if program == "fr-top-frame-13-boss-cross" and check == "depth"
    )
    assert axis_over_bed + depth_13 > 0.0
    assert _param(envelope["deepest_cut_mm"][-1]) == pytest.approx(axis_over_bed + depth_13, abs=0.02)


_SVG = "{http://www.w3.org/2000/svg}"


def _drawn(name: str) -> tuple[ET.Element, list[float]]:
    root = ET.parse(_process_plans.plan_path(STEM).parent / "diagrams" / name).getroot()
    title = next(t.text for t in root.iter(f"{_SVG}text") if t.get("class") == "title")
    return root, [float(v) for v in re.findall(r"(\d+(?:\.\d+)?) px/mm", title)]


def _rects(root: ET.Element, kind: str) -> list[tuple[float, float, float, float]]:
    return [tuple(float(r.get(k)) for k in ("x", "y", "width", "height"))
            for r in root.iter(f"{_SVG}rect") if r.get("class") == kind]


def _openings(root: ET.Element) -> list[tuple[str, float, float]]:
    """Each pair of jaws drawn: ("above" or "end", the opening in px, the
    fixed jaw's inner edge in px). The fixed jaw is the upper one seen from
    above, the right one end on."""
    clamps = _rects(root, "clamp")
    out = []
    for k, a in enumerate(clamps):
        for b in clamps[k + 1:]:
            if math.isclose(a[0], b[0]) and math.isclose(a[2], b[2]):
                upper, lower = sorted((a, b), key=lambda r: r[1])
                out.append(("above", lower[1] - upper[1] - upper[3], upper[1] + upper[3]))
            elif math.isclose(a[1], b[1]) and math.isclose(a[3], b[3]):
                left, right = sorted((a, b), key=lambda r: r[0])
                out.append(("end", right[0] - left[0] - left[2], right[0]))
    return out


def _column(root: ET.Element, x: float) -> list[tuple[float, float]]:
    """The kept metal an end view draws at ``x`` px: its bands (top, bottom
    in px), merged."""
    bands = sorted((r[1], r[1] + r[3]) for r in _rects(root, "part-kept") if r[0] - 1e-6 <= x <= r[0] + r[2] + 1e-6)
    merged: list[list[float]] = []
    for top, bottom in bands:
        if merged and top <= merged[-1][1] + 0.2:
            merged[-1][1] = max(merged[-1][1], bottom)
        else:
            merged.append([top, bottom])
    return [tuple(band) for band in merged]


def test_each_setup_picture_draws_the_pieces_as_held() -> None:
    """The setup pictures, to their stated scales: the jaws open to the width
    held; end on, the kept metal at each piece's flange and web, the
    parallels and the jacks at their heights; from above, the copes and the
    hub where the files cut them; Setup 10's section across EAST at its own
    size. Round 4: Setup 8's picture drew EAST at the blank's 50.8 with the
    copes on the blanks' middles."""
    s, wrong = _pieces(), {}

    def check(what: str, got: float, want: float, scale: float) -> None:
        if not math.isclose(got / scale, want, abs_tol=0.6 / scale):
            wrong[what] = (round(got / scale, 3), round(want, 3))

    for _, name, setup in _vise_pictures():
        root, scales = _drawn(name)
        for view, opening, _ in _openings(root):
            check(f"{name} {view}: across the jaws", opening, _param(setup["vise_hold"]["across_jaws_mm"]),
                  scales[0] if view == "above" else scales[-1])
    # End on, at the end of the picture's first file (p02 draws file 02, the
    # outer sides up): (each piece's span across from its jaw, the kept bands
    # at its flange and at its web's middle, mm above Z0).
    end_on = {
        "p02.svg": (_setup("files 02 and 03"), [
            (s["hpw"], [(0.0, s["rail_w"])], [(0.0, s["rail_w"] - s["rebate_rail"])])] * 2, None),
        "p06.svg": (_setup("file 06"), [
            (s["hpw"], [(0.0, s["west_w"])], [(0.0, s["west_w"] - s["rebate_side"])]),
            (s["east_pw"], [(0.0, s["east_face"])], [(0.0, s["east_face"] - s["rebate_side"])])], None),
        "p09.svg": (_setup("files 09, 10"), [
            (s["hpw"], [(0.0, s["side_w"])], [(s["rebate_side"], s["side_w"] - s["rebate_side"])]),
            (s["east_pw"], [(0.0, s["side_w"])], [(s["rebate_side"], s["side_w"] - s["rebate_side"])])],
            s["rebate_side"]),
    }
    for name, (setup, pieces, jack) in end_on.items():
        root, (scale,) = _drawn(name)
        (_, opening, fixed), = _openings(root)
        parallel = _param(setup["vise_hold"]["parallel_height_mm"])
        supports = _rects(root, "fixture-support")
        z0 = min(r[1] for r in supports)
        for x, y, w, h in supports:
            if w / scale < 4.0:
                check(f"{name}: a parallel", h, parallel, scale)
                z0 = y
            elif jack is not None:
                check(f"{name}: a jack under a web", h, parallel + jack, scale)
        moving = fixed - opening
        for k, (span, at_flange, at_web) in enumerate(pieces):
            for where, u, bands in (("flange", s["flange_pw"] / 2, at_flange), ("web", (s["flange_pw"] + span) / 2, at_web)):
                x = fixed - u * scale if k == 0 else moving + u * scale
                drawn = _column(root, x)
                if len(drawn) != len(bands):
                    wrong[f"{name} piece {k + 1} {where}: bands"] = (drawn, bands)
                    continue
                for (top, bottom), (lo, hi) in zip(drawn, bands):
                    check(f"{name} piece {k + 1} {where}: top", z0 - top, hi, scale)
                    check(f"{name} piece {k + 1} {where}: bottom", z0 - bottom, lo, scale)
    root, (scale,) = _drawn("p07.svg")
    (_, _, fixed), = _openings(root)
    copes = sorted({round(float(c.get("cy")), 1) for c in root.iter(f"{_SVG}circle")
                    if c.get("class") == "hidden" and math.isclose(float(c.get("r")) / scale, s["boss_r"], abs_tol=0.1)})
    if len(copes) != 2:
        wrong["p07.svg: cope rows"] = copes
    else:
        check("p07.svg: EAST's copes", copes[0] - fixed, s["from_inner"], scale)
        check("p07.svg: WEST's copes", copes[1] - fixed, s["east_face"] + s["from_inner"], scale)
    root, (scale,) = _drawn("p08.svg")
    (_, _, fixed), = _openings(root)
    barrel = next(c for c in root.iter(f"{_SVG}circle") if c.get("class") == "part-kept")
    check("p08.svg: the hub barrel", float(barrel.get("cy")) - fixed, s["from_inner"], scale)
    check("p08.svg: the hub barrel's radius", float(barrel.get("r")), s["hub_r"], scale)
    parallel_mm = _param(_setup("files 09, 10")["vise_hold"]["parallel_height_mm"])
    sections = [name for _, name, setup in _vise_pictures() if setup is _setup("files 09, 10")
                and "section across EAST" in next(t.text for t in _drawn(name)[0].iter(f"{_SVG}text") if t.get("class") == "title")]
    assert len(sections) == 2, sections
    for name in sections:
        root, (scale,) = _drawn(name)
        kept = [[float(v) for v in pair.split(",")] for e in root.iter(f"{_SVG}polygon") if e.get("class") == "part-kept"
                for pair in e.get("points").split()]
        kept += [pt for x, y, w, h in _rects(root, "part-kept") for pt in ([x, y], [x + w, y + h])]
        xs, ys = [pt[0] for pt in kept], [pt[1] for pt in kept]
        check(f"{name}: EAST across the jaws", max(xs) - min(xs), s["east_pw"], scale)
        check(f"{name}: EAST's height at the set boss", max(ys) - min(ys), s["east_boss"], scale)
        (_, _, _, parallel), = [r for r in _rects(root, "fixture-support")]
        check(f"{name}: the parallel", parallel, parallel_mm, scale)
    assert wrong == {}


def _vise_pictures() -> list[tuple[str, str, dict]]:
    """Every picture a vise setup or any of its ops prints: (setup title,
    diagram file name, setup)."""
    found = []

    def walk(node, setup):
        if isinstance(node, dict):
            if isinstance(node.get("diagram"), dict):
                found.append((setup["title"], Path(node["diagram"]["file"]).name, setup))
            for value in node.values():
                walk(value, setup)
        elif isinstance(node, list):
            for value in node:
                walk(value, setup)

    for setup in PLAN["setups"]:
        if isinstance(setup.get("vise_hold"), dict):
            walk(setup, setup)
    return found


def test_every_vise_picture_draws_its_own_setups_parallels() -> None:
    """Every picture of a vise setup, the setup's own and each op's: the
    parallels it draws end on stand at the setup's parallel height, and a
    label that names parallels by size names that height. Round 4: Setup 10
    moved to the 5/8 parallels and its drill picture kept the 1/2."""
    pictures = _vise_pictures()
    assert len({name for _, name, _ in pictures}) >= 14, sorted({name for _, name, _ in pictures})
    wrong = {}
    for _, name, setup in pictures:
        parallel = _param(setup["vise_hold"]["parallel_height_mm"])
        size = str(Fraction(parallel / 25.4).limit_denominator(64))
        root, scales = _drawn(name)
        for x, y, w, h in _rects(root, "fixture-support"):
            if w / scales[-1] < 4.0 and not math.isclose(h / scales[-1], parallel, abs_tol=0.6 / scales[-1]):
                wrong[f"{name}: a parallel"] = (round(h / scales[-1], 3), parallel)
        for text in root.iter(f"{_SVG}text"):
            for named in re.findall(r"(\d+/\d+)(?: in)? parallels?\b", text.text or ""):
                if named != size:
                    wrong[f"{name}: {text.text}"] = (named, size)
    assert wrong == {}


def _leaders_on_clamps(root: ET.Element) -> list[str]:
    """The labels whose leader ends on a clamp drawn over whatever is under
    it, without naming a clamp: the dot lands on the clamp, not the thing."""
    names = re.compile(r"clamp|jaw|magnet|vise|stud", re.I)
    shapes = [e for e in root.iter() if e.tag in (f"{_SVG}rect", f"{_SVG}circle")
              and e.get("class") not in (None, "paper", "leader-dot")]

    def under(e: ET.Element, x: float, y: float) -> bool:
        if e.tag == f"{_SVG}circle":
            return math.hypot(x - float(e.get("cx")), y - float(e.get("cy"))) <= float(e.get("r"))
        rx, ry, w, h = (float(e.get(k)) for k in ("x", "y", "width", "height"))
        return rx <= x <= rx + w and ry <= y <= ry + h

    off = []
    kids = list(root)
    for k, dot in enumerate(kids):
        if dot.get("class") != "leader-dot":
            continue
        x, y = float(dot.get("cx")), float(dot.get("cy"))
        label = "".join(next(e for e in kids[k + 1:] if e.tag == f"{_SVG}text").itertext())
        top = [e for e in shapes if under(e, x, y)]
        if top and top[-1].get("class") == "clamp" and not names.search(label):
            off.append(label)
    return off


def test_every_leader_lands_on_what_it_names_not_a_clamp() -> None:
    """Every picture in the plan: a leader whose dot lands on a clamp names
    the clamp. Traveler round 31: Setups 16 and 18's 'jack and block under
    the crossbar' and their '1-2-3 blocks' ended on the step clamps drawn
    over them."""
    pictures = sorted((_process_plans.plan_path(STEM).parent / "diagrams").glob("*.svg"))
    assert len(pictures) >= 30, pictures
    off = {f.name: labels for f in pictures if (labels := _leaders_on_clamps(ET.parse(f).getroot()))}
    assert off == {}


def _engagements(ctx: dict) -> dict[str, float]:
    """Each program in which the ball follows the 1/2 in end mill, run in
    order over a height map of its stock (.5 mm cells): for each ball
    section, the thickest layer any one of its feed moves takes off a spot,
    its axial depth of cut."""
    cell, found = 0.5, {}
    job_of = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    for _name, sections in RECIPE.PROGRAMS:
        if isinstance(sections[0], str):
            continue
        jobs = [job_of[group[0]] for group in sections]
        if not any(job["shape"] == "ballend" for job in jobs):
            continue
        (x0, x1), (y0, y1), (z0, z1) = jobs[0]["stock"]
        pad = 25.0
        ox, oy = x0 - pad, y0 - pad
        height = np.full((int((x1 - x0 + 2 * pad) / cell) + 1, int((y1 - y0 + 2 * pad) / cell) + 1), z0 - 100.0)
        height[round(pad / cell):round((x1 - ox) / cell) + 1, round(pad / cell):round((y1 - oy) / cell) + 1] = z1
        for job in jobs:
            if job["shape"] not in ("endmill", "ballend"):
                continue
            r, ball = job["dia"] / 2, job["shape"] == "ballend"
            reach = int(r / cell) + 2
            offsets = np.arange(-reach, reach + 1) * cell
            deepest, at = 0.0, {}
            for line in (line for op in job["ops"] for line in op[2]):
                to = {**at, **{k: float(v) for k, v in re.findall(r"([XYZ])(-?\d+\.\d+)", line)}}
                if line.startswith("G1") and len(at) == 3:
                    a = np.array([at["X"], at["Y"], at["Z"]])
                    b = np.array([to["X"], to["Y"], to["Z"]])
                    lo_i, hi_i = (round((min(a[0], b[0]) - ox) / cell) - reach, round((max(a[0], b[0]) - ox) / cell) + reach + 1)
                    lo_j, hi_j = (round((min(a[1], b[1]) - oy) / cell) - reach, round((max(a[1], b[1]) - oy) / cell) + reach + 1)
                    before = height[lo_i:hi_i, lo_j:hi_j].copy()
                    for t in np.linspace(0.0, 1.0, max(1, math.ceil(math.hypot(*(b - a)[:2]) / cell)) + 1)[1:]:
                        x, y, z = a + (b - a) * t
                        ci, cj = round((x - ox) / cell), round((y - oy) / cell)
                        d2 = (offsets + ox + ci * cell - x)[:, None] ** 2 + (offsets + oy + cj * cell - y)[None, :] ** 2
                        inside = d2 < r * r
                        surface = z + r - np.sqrt(np.where(inside, r * r - d2, 0.0)) if ball else np.full(d2.shape, z)
                        window = height[ci - reach:ci + reach + 1, cj - reach:cj + reach + 1]
                        window[inside] = np.minimum(window[inside], surface[inside])
                    deepest = max(deepest, float((before - height[lo_i:hi_i, lo_j:hi_j]).max()))
                at = to
            if ball:
                found[job["label"]] = deepest
    return found


def test_each_ball_pass_cuts_no_deeper_than_its_declared_depth(ctx) -> None:
    """Rest material: wherever the 1/4 in ball follows the 1/2 in end mill,
    no move of it meets more metal above it than its cut's declared
    axial_doc_mm. Round 4: the root passes ran full depth into the R.25
    corners the end mill left at the crossbar's land, the hub's rib and the
    crossbar's pocket ends (11.43 deep in file 03, at the .120 declared)."""
    found = _engagements(ctx)
    assert set(found) == {"rails outer root", "rails inner root", "side rails inner root", "side rails outer root", "crossbar root"}
    deep = {label: round(depth, 3) for label, depth in found.items()
            if depth > RECIPE._cut(PLAN, label, "axial_doc_mm") + 0.05}
    assert deep == {}

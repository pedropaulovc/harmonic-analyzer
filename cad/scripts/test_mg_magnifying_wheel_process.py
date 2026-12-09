"""The magnifying wheel's CAM recipe agrees with its model and plan.

``cad/process/mg_magnifying_wheel/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest with no FreeCAD
and no SolidWorks, and refuses any plan number that disagrees with the model,
the shop or the holding. The posted programs are stood in for by the recipe's
own lines under the grbl post's tool-change blocks, so every check the recipe
declares runs on them, and seeded faults show each check catches what it
guards.
"""

from __future__ import annotations

import copy
import math
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import cam_nc
import export_features
import mg_magnifying_wheel_geom as geom

STEM = "mg_magnifying_wheel"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "wheel.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min; the stop file's lines after its M6, ending with its M30."""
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
            "\n".join(map(_gcode.to_inches, _gcode.resume_after_tool_changes(text))) + "\n", encoding="utf-8"
        )


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {"spot": 1, "drill-50": 2, "drill-60": 3, "em": 4}
    assert [name for name, _groups in RECIPE.PROGRAMS] == [
        RECIPE.WINDOWS,
        RECIPE.AGAIN,
        RECIPE.CLOCK,
        RECIPE.TIE2,
    ]
    # The arcs stand no further apart than the plan's stepover and reach
    # from the boss to the rim bore less the finish pass.
    radii = ctx["window_radii"]
    p = PLAN["parameters"]
    reach = (
        geom.SPOKE_X1
        - geom.SPOKE_OVERLAP
        - geom.HUB_DIA / 2
        - 2 * (2.38125 + p["window_finish_mm"])
    )
    assert math.isclose(radii[-1] - radii[0], reach, abs_tol=1e-6)
    assert (
        max(b - a for a, b in zip(radii, radii[1:], strict=False))
        <= p["window_stepover_mm"]
    )


def test_the_plans_typed_sheet_values_are_the_models() -> None:
    p = PLAN["parameters"]
    # The printed SPIGOT ROOT R.004 MAX and the spokes' front face.
    assert math.isclose(
        p["root_radius_max_in"] * IN, geom.SPIGOT_ROOT_R_MAX, abs_tol=1e-9
    )
    assert math.isclose(
        p["root_radius_max_in"] * IN,
        FEATURES["features"]["spigot"]["root_radius_max"],
        abs_tol=1e-9,
    )
    assert math.isclose(
        p["front_floor_z_in"] * IN,
        geom.HUB_LEN - geom.HUB_BACK_Z - geom.SPOKE_AXIAL / 2,
        abs_tol=0.005,
    )
    # The recipe's spoke stations are the model's sketch.
    assert RECIPE.SPOKE_OVERLAP_MM == geom.SPOKE_OVERLAP
    # The saw's gate leaves Setup 2 its room: the slice less the facing, the
    # turned length and .05 short of the jaws is what the jaws hold.
    assert (
        p["slice_min_in"] - p["face_allowance_in"] - p["s2_turn_in"] - 0.05
        >= 0.33 - 1e-9
    )
    assert math.isclose(
        p["s2_out_mm"] / IN,
        p["face_allowance_in"] + p["s2_turn_in"] + 0.05,
        abs_tol=1e-6,
    )
    # The bar cleans up to the rim.
    assert p["bar_dia_min_in"] * IN > FEATURES["features"]["rim"]["dia"][1]
    # Setup 3 grips the finished rim OD in the 4-jaw over soft strips (#4270).
    s3_hold = PLAN["setups"][2]["lathe_hold"]
    assert isinstance(s3_hold, dict)
    assert s3_hold["chuck"] == "chuck-4jaw-6"
    assert s3_hold["grip_diameter_mm"] == "{{cad.rim_dia_mm}}"
    assert s3_hold["stickout_mm"] == "{{process.s3_out_mm}}"
    lo, hi = SHOP["workholding"]["chuck-4jaw-6"]["grip_range_mm"]
    assert lo <= FEATURES["features"]["rim"]["nominal_dia"] <= hi


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _groups in RECIPE.PROGRAMS}


def test_the_window_outline_is_the_models(ctx) -> None:
    """The finish pass's arcs stand the cutter's radius inside the model's
    fillets, the boss and the rim bore."""
    g = RECIPE._geometry(FEATURES)
    window = RECIPE._Window(g, 0)
    radius = 2.38125
    elements = window.elements(radius)
    radii = [math.dist(e["start"], e["centre"]) for e in elements if "centre" in e]
    assert [round(r, 4) for r in radii] == [
        round(geom.HUB_FILLET_R - radius, 4),
        round(geom.RIM_FILLET_R - radius, 4),
        round(geom.SPOKE_X1 - geom.SPOKE_OVERLAP - radius, 4),
        round(geom.RIM_FILLET_R - radius, 4),
        round(geom.HUB_FILLET_R - radius, 4),
        round(geom.HUB_DIA / 2 + radius, 4),
    ]
    # Each element starts where the last ended, and each line is tangent to
    # its two fillets (it leaves the spoke its sketched flank).
    for a, b in zip(elements, elements[1:] + elements[:1], strict=True):
        assert math.dist(a["end"], b["start"]) < 1e-9
    for i in (1, 5):
        line, before = elements[i], elements[i - 1]
        d = (line["end"][0] - line["start"][0], line["end"][1] - line["start"][1])
        v = (
            line["start"][0] - before["centre"][0],
            line["start"][1] - before["centre"][1],
        )
        assert abs(d[0] * v[0] + d[1] * v[1]) < 1e-6
    # The spoke left between two windows is the model's: root and tip widths
    # at the sketch's stations.
    (p0, d, _n), _other = window.flanks
    assert math.isclose(2 * abs(p0[1]), geom.SPOKE_ROOT_WIDTH, abs_tol=1e-9)
    t = (geom.SPOKE_X1 - p0[0]) / d[0]
    assert math.isclose(2 * abs(p0[1] + t * d[1]), geom.SPOKE_TIP_WIDTH, abs_tol=1e-9)


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("front_floor_z_in", 0.54, "front_floor_z_in"),
        ("spot_dia_mm", 2.0, "pilot's point|under its drill"),
        ("drill_50_full_mm", 9.0, "counter-drill's depth"),
        ("drill_50_tip_mm", -18.0, "drill_50_tip_mm"),
        ("drill_60_tip_mm", -19.0, "drill_60_tip_mm"),
        ("window_bottom_mm", -19.7, "window_bottom_mm"),
        ("window_level_mm", 2.0, "window_level_mm|axial_doc_mm"),
        ("front_recess_in", 0.07, "front_recess_in"),
        ("bond_area_mm2", 3000.0, "bond_area_mm2"),
        ("em_out_min_in", 0.5, "em_out_min_in"),
        ("drill_60_out_min_in", 0.9, "drill_60_out_min_in"),
        ("tie2_tip_mm", -5.0, "tie2_tip_mm"),
        ("tie2_wall_mm", 4.0, "tie2_wall_mm"),
        ("groove_depth_mm", 0.5, "groove_depth_mm"),
        ("support_below_top_in", 1.2, "support_below_top_in"),
        ("dot_radius_in", 1.6, "rim's front face"),
        ("z_touch_x_in", 0.3, "Z touch"),
        ("em_feed_per_min_mm", 300.0, "em_feed_per_min_mm"),
        ("drill_60_feed_per_min_mm", 71.12, "drill_60_feed_per_min_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, op: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``op`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(o[2] for job in seeded["jobs"] for o in job["ops"] if o[0] == op)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("op", "pick", "change", "check"),
    [
        # TIE 1 drilled short of the hub's back face.
        (
            "tie1_drill",
            lambda line: line.startswith("G1 Z-20.405"),
            lambda line: line.replace("Z-20.405", "Z-19.000"),
            "holes",
        ),
        # The end mill rapided down into the spokes.
        (
            "windows",
            lambda line: line.startswith("G0 Z-12.510"),
            lambda line: "G0 Z-14.000",
            "rapid",
        ),
        # TIE 2 stopped inside the rim.
        (
            "tie2_drill",
            lambda line: line.startswith("G1 Z-6.805"),
            lambda line: line.replace("Z-6.805", "Z-4.000"),
            "holes",
        ),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(
    ctx, tmp_path, op, pick, change, check
) -> None:
    seeded = _seed(ctx, op, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


def test_a_window_arc_left_out_leaves_metal_the_cleared_check_finds(
    ctx, tmp_path
) -> None:
    """Drop the last level's outermost roughing arc and the outline pass of
    the first window: the web stands there, and the check says so."""
    seeded = copy.deepcopy(ctx)
    lines = next(
        o[2] for job in seeded["jobs"] for o in job["ops"] if o[0] == "windows"
    )
    end = next(
        i
        for i, line in enumerate(lines)
        if i > 0 and line == "G0 Z5.000" and lines[i - 1].startswith("G0 Z-12.5")
    )
    bottom = f"Z{PLAN['parameters']['window_bottom_mm']:.3f}"
    start = next(i for i, line in enumerate(lines) if bottom in line)
    del lines[start + 6 : end - 1]
    _post(seeded, tmp_path)
    assert "cleared" in {finding.check for finding in _findings(seeded, tmp_path)}


def _fillet_arcs(lines: list[str]) -> list[float]:
    """The Z of every arc not struck about the wheel's axis: an outline's
    fillets (the roughing arcs and the rim and boss arcs are about the axis)."""

    def word(line: str, letter: str) -> float | None:
        for token in line.split():
            if token[0] == letter:
                return float(token[1:])
        return None

    x = y = z = 0.0
    found = []
    for line in lines:
        i, j = word(line, "I"), word(line, "J")
        if i is not None and j is not None and math.hypot(x + i, y + j) > 1.0:
            found.append(z)
        x, y, z = (
            word(line, "X") if word(line, "X") is not None else x,
            word(line, "Y") if word(line, "Y") is not None else y,
            word(line, "Z") if word(line, "Z") is not None else z,
        )
    return found


def test_every_level_ends_round_its_outline_and_the_spring_pass_is_the_outline_alone(
    ctx,
) -> None:
    """The finish pass meets process.window_finish_mm of metal all round only
    if each roughing level traces the outline that far inside the wall: four
    fillets a window, at each of the three levels and again on the finish
    pass. The spring pass is that last outline alone, entered in the open
    window."""
    ops = {o[0]: o[2] for job in ctx["jobs"] for o in job["ops"]}
    p = PLAN["parameters"]
    bottom = p["window_bottom_mm"]
    levels = sorted({round(z, 3) for z in _fillet_arcs(ops["windows"])})
    assert len(levels) == 3 and levels[0] == bottom
    per_level = {
        level: sum(1 for z in _fillet_arcs(ops["windows"]) if round(z, 3) == level)
        for level in levels
    }
    assert per_level == {levels[0]: 6 * 4 * 2, levels[1]: 6 * 4, levels[2]: 6 * 4}
    again = ops["windows_again"]
    assert [round(z, 3) for z in _fillet_arcs(again)] == [bottom] * (6 * 4)
    assert sum(1 for line in again if line.startswith("G1 Z")) == 6
    assert len(again) < len(ops["windows"]) / 5


def test_setup_5_models_the_rim_window_span() -> None:
    for setup in PLAN["setups"]:
        beam = setup.get("beam")
        if isinstance(beam, dict):
            assert beam.get("hold") != "solid"
    edge = PLAN["setups"][4]
    beam = edge["beam"]
    assert beam["axis"] == "x"
    assert beam["hold"] == "between"
    a, b = beam["supports_mm"]
    assert 0.0 < a < 50.0 < b < FEATURES["features"]["rim"]["nominal_dia"]
    tie2_cuts = [
        cut
        for op in edge["operations"]
        for cut in op.get("milling_cuts", ())
    ]
    assert [(c["name"], c["phase"], c["stations_mm"]) for c in tie2_cuts] == [
        ("tie 2 drill", "finish", [50.0])
    ]

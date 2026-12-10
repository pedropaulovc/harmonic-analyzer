"""The gooseneck's bend-form CAM recipe agrees with its model and plan.

``cad/process/sm_gooseneck/cam.py`` writes the bend form's two plates'
paths itself; its ``context`` runs here on the drawing's requirement manifest
with no FreeCAD and no SolidWorks, and refuses any plan number that disagrees
with the model, the shop or the holding: the groove against the tube's O.D.
band, the ball's reach, the wrap the form allows against the bend's angle
band and the springback allowance, the ovality limit and the saw lines. The
posted programs are stood in for by the recipe's own lines under the grbl
post's tool-change blocks, so every check the recipe declares runs on them,
and seeded faults show each check catches what it guards.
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
from _test_probe_body import BODY_R_IN
import cam_nc
import export_features

STEM = "sm_gooseneck"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "gooseneck.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, then per
    section an M6 block (M5, the operator's %msg, M6, M3) and its lines, the
    feeds in in/min; a manual section (the screw stop) as its own G-code, the
    same tool's next section from its own M3."""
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
        previous = None
        for keys in groups:
            if keys[0] in ctx["manual"]:
                manual = ctx["manual"][keys[0]]
                text += manual["gcode"]
                previous = manual["tool"]
                continue
            job = sections[keys[0]]
            number = ctx["numbers"][job["tool"]]
            if number != previous:
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                    f"M6 T{number}",
                ]
            text.append(f"M3 S{job['rpm']:g}")
            previous = number
            for key in keys:
                text += [
                    line.format(
                        feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}"
                    )
                    for line in lines_of[key]
                ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_numbers_the_tools_and_mirrors_plate_b(context) -> None:
    assert context["numbers"] == {"em-half": 1, "ball": 2}
    assert RECIPE.LOAD_FIRST_TOOL == ("sm-gooseneck-01-form-a", "sm-gooseneck-02-form-b")
    a, b = context["frames"]["a"], context["frames"]["b"]
    assert a["x"] == pytest.approx([-v for v in reversed(b["x"])])
    assert a["y"] == b["y"]


def test_the_groove_fits_the_tube_and_the_form_wraps_past_the_springback() -> None:
    p = PLAN["parameters"]
    bend, blank = FEATURES["features"]["bend"], FEATURES["features"]["blank"]
    od_min, od_max = blank["od"]
    # The largest tube sits in the groove; the least is snug.
    assert od_max / 2 <= p["groove_radius_mm"] <= od_min / 2 + p["groove_snug_max_mm"]
    # The ball cuts the whole groove radius within its flutes.
    ball = SHOP["tools"]["ball-endmill-carbide-2fl-1-4"]
    assert ball["diameter_mm"] / 2 < p["groove_radius_mm"] <= ball["flute_length_mm"]
    # The form takes the bend's widest angle plus the springback allowance,
    # and its cove runs on past that departure to the back edge.
    assert p["wrap_max_deg"] >= bend["angle"][1] + p["springback_max_deg"]
    clear = math.degrees(
        math.acos(1 - p["groove_radius_mm"] / bend["centreline_radius"])
    )
    assert p["back_edge_angle_deg"] >= p["wrap_max_deg"] - 90 + clear


def test_the_probe_body_clears_the_clamps() -> None:
    """#4222's WP-500 rule: the probe's body (R .83) stands .80 over the ball,
    and the step clamps' heights are not on record, so every touch keeps the
    probe's axis more than R plus half a 1 in strap off each strap. The straps
    run along X from studs beyond the plate's ends (inches, from the end the
    form's clamps come from and the back edge; plate B is plate A mirrored)."""
    p = PLAN["parameters"]
    inch = 25.4
    length, width = p["plate_length_in"], p["plate_width_in"]
    r = p["probe_radius_mm"] / inch
    # Each strap: its clamp point and the side its stud stands on.
    straps = [
        (p["clamp_left_from_end_mm"] / inch, p["clamp_left_from_back_mm"] / inch, -1),
        (p["clamp_mid_from_end_mm"] / inch, p["clamp_mid_from_back_mm"] / inch, -1),
        (p["clamp_waste_from_end_mm"] / inch, p["clamp_waste_from_back_mm"] / inch, +1),
    ]

    def off(x: float, y: float) -> float:
        least = math.inf
        for cx, cy, side in straps:
            along = max(0.0, (cx - x) * side)  # past the clamp point, away from the stud
            least = min(least, math.hypot(along, y - cy))
        return least

    touches = [
        (0.5, 0.5),  # Z0
        (-r, width - 0.5),  # X on the end, 1/2 in behind the front edge
        (0.5, -r),  # the back edge, 1/2 in from each end
        (length - 0.5, -r),
    ]
    for x, y in touches:
        assert off(x, y) > BODY_R_IN + 0.5
    # The Y0 touch on the back edge, anywhere along it.
    assert min(off(x / 10, -r) for x in range(int(length * 10) + 1)) > BODY_R_IN + 0.5


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {"sm-gooseneck-01-form-a", "sm-gooseneck-02-form-b"}


def test_each_plate_stays_inside_the_mills_reach_on_the_table(context, tmp_path) -> None:
    """#4225/#4238: each plate's file and touches inside the spindle's
    13.9-187.9 mm back from the table's front edge where the plan puts the
    board, and the board's back edge (flush with the plate's) clear of the
    column's bracket."""
    _post(context, tmp_path)
    travel = SHOP["machines"]["pm-30mv"]["travel_mm"]
    assert cam_nc.travel_findings(tmp_path, context["clampings"], travel) == []
    assert sorted(p for c in context["clampings"] for p in c["programs"]) == [name for name, _ in RECIPE.PROGRAMS]
    # The placement sits within 2 mm of both ends of its window.
    for shift in (-2.0, 2.0):
        moved = [{**c, "table_y0_mm": c["table_y0_mm"] + shift} for c in context["clampings"]]
        assert {f.check for f in cam_nc.travel_findings(tmp_path, moved, travel)} == {"travel"}
    # The back edge stands 15.9 short of the bracket: 6 mm more is refused.
    deeper = [{**c, "rear_mm": c["rear_mm"] + 6.0} for c in context["clampings"]]
    assert {f.check for f in cam_nc.travel_findings(tmp_path, deeper, travel)} == {"column"}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("groove_radius_mm", 6.3, "largest O.D."),
        ("groove_radius_mm", 7.0, "groove_snug_max_mm"),
        ("springback_max_deg", 20.0, "wrap_max_deg"),
        ("wrap_max_deg", 120.0, "back_edge_angle_deg"),
        ("back_edge_angle_deg", 30.0, "back_edge_angle_deg"),
        ("form_back_y_mm", 45.5, "form_back_y_mm"),
        ("tube_tail_mm", 40.0, "tube_stop_x_mm"),
        ("stop_to_end_mm", 20.0, "arc_from_end_mm"),
        ("cutter_tip_below_mm", 3.5, "flutes"),
        ("groove_step_deg", 7.0, "divide 180"),
        ("stud_hole_x_mm", 60.0, "too near the groove"),
        ("clamp_waste_from_end_mm", 180.0, "waste's clamp"),
        ("ovality_fraction_max", 0.03, "ovality_max_mm"),
        ("arm_line_mm", 94.0, "arm_line_mm"),
        ("foot_line_mm", 500.0, "foot_line_mm"),
        ("x_set_b_mm", 115.0, "x_set_b_mm"),
        ("b_hole_station_mm", 157.97, "b_hole_station_mm"),
        ("tool_y_span_mm", 183.99, "tool_y_span_mm"),
        ("form_y0_table_mm", 116.0, "form_y0_table_mm"),
        ("form_jog_lo_mm", 119.113, "form_jog_lo_mm"),
        ("form_jog_hi_mm", 64.878, "form_jog_hi_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


@pytest.mark.parametrize("spoil_cut_max_mm", [0.5, 1.2])
def test_the_arc_cut_deeper_into_the_board_than_allowed_is_refused(spoil_cut_max_mm) -> None:
    """The arc's last level goes 1.27 mm below the thinnest plate's
    underside: a spoil_cut_max_mm under that is refused."""
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["spoil_cut_max_mm"] = spoil_cut_max_mm
    with pytest.raises(ValueError, match="deeper into the spoil board than spoil_cut_max_mm"):
        _context(plan)


@pytest.mark.parametrize(
    "washer_r_mm",
    [
        # A 2 in O.D. washer.
        RECIPE.IN,
        # A washer whose edge just passes the kerf's inner edge (the bend
        # radius) beyond the farther stud hole.
        FEATURES["features"]["bend"]["centreline_radius"]
        - math.hypot(PLAN["parameters"]["stud_hole_x_mm"], PLAN["parameters"]["stud_hole_1_y_mm"])
        + 0.01,
    ],
)
def test_a_lag_screw_washer_reaching_the_arcs_kerf_is_refused(monkeypatch, washer_r_mm) -> None:
    monkeypatch.setattr(RECIPE, "SCREW_WASHER_R_MM", washer_r_mm)
    with pytest.raises(ValueError, match="washers reach .* into the arc's kerf"):
        _context()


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
        # The arc's last level stopped short of the plate's underside.
        (
            "outline_a",
            lambda line: "Z-13.843" in line,
            lambda line: line.replace("Z-13.843", "Z-12.000"),
            "cleared",
        ),
        # The ball's centred pass run high: the offset steps alone leave the
        # core round the groove's centre line at the plate top.
        (
            "groove_a",
            lambda line: line.startswith("G1 Z-3.175"),
            lambda line: "G1 Z-3.000 F{plunge}",
            "cleared",
        ),
        # The groove's deepest level run .5 mm off its centre line.
        (
            "groove_a",
            lambda line: line.startswith("G0 X-62.720 Y-76.200"),
            lambda line: line.replace("Y-76.200", "Y-75.700"),
            "cleared",
        ),
        # The ball's first move taken across the left clamp's strap.
        (
            "groove_a",
            lambda line: line.startswith("G0 X-62.720"),
            lambda line: "G0 X-90.000 Y-50.000",
            "keep_out",
        ),
        # A stud hole's rapid re-entry taken below the peck it reached.
        (
            "holes_b",
            lambda line: line.startswith("G0 Z-2.961"),
            lambda line: "G0 Z-5.000",
            "rapid",
        ),
        # A stud hole stopped a level short.
        (
            "holes_a",
            lambda line: line.startswith("G1 Z-13.843"),
            lambda line: "G1 Z-10.500 F{plunge}",
            "holes",
        ),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(
    context, tmp_path, op, pick, change, check
) -> None:
    seeded = _seed(context, op, pick, change)
    _post(seeded, tmp_path)
    found = _findings(seeded, tmp_path)
    assert any(check in f"{finding.check} {finding.detail}" for finding in found), found


def test_the_screw_stop_without_its_spindle_stop_is_caught(context, tmp_path) -> None:
    """The operator's hands go under T1 at the screw stop: an M0 with the
    spindle still running is refused."""
    seeded = copy.deepcopy(context)
    stop = seeded["manual"]["screws_a"]
    stop["gcode"] = [line for line in stop["gcode"] if line != "M5"]
    _post(seeded, tmp_path)
    found = _findings(seeded, tmp_path)
    assert any(f.check == "pauses" for f in found), found

"""The removable sprockets' CAM recipe agrees with its model, plan and tooth form.

``cad/process/pd_transgear_removable/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest with no FreeCAD
and no SolidWorks, and refuses any plan number that disagrees with the
model, the shop or the holding. The recipe reads no tooth form: the plan's
gap-pin centres, tooth lands and the recipe's tooth counts and pattern turn
are held here to ``pd_transgear_removable_spec``. Each posted program is
stood in for by the recipe's own section lines under the grbl post's
tool-change block, so every check the recipe declares runs on it, and
seeded faults show each check catches what it guards.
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
import stock_bom
import pd_transgear_removable_spec as SPEC

STEM = "pd_transgear_removable"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
SHOP = _process_plans.load_shop()
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4


def _statuses() -> dict[str, str]:
    """Inventory key -> status of each item the plan's setups use, as the
    sheet's availability rows (prechips) and the stock list read them."""
    return stock_bom.plan_availability(
        PLAN,
        _process_plans.load_shop(),
        stock_bom._shop_equipment.load(),
        stock_bom.load_stock(),
        _process_plans.plan_path(STEM).parent,
    )


def _context(plan: dict = PLAN, shop: dict = SHOP) -> dict:
    return RECIPE.context(FEATURES, plan, shop, "cam.step")


@pytest.fixture(scope="module")
def ctx() -> dict:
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
        for (key,) in groups:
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


def _pin_centre(teeth: int, pin_dia: float) -> float:
    """The centre of a pin of ``pin_dia`` (over the seating curve's) bearing
    on both working curves of one ANSI B29.1 gap, from the wheel's axis."""
    g = SPEC.gap_geometry(teeth)
    radius = pin_dia / 2
    assert radius > g["seat_r"]
    x = g["working_cx"] - math.sqrt((g["working_r"] - radius) ** 2 - g["working_cy"] ** 2)
    # The contact lies on the working arc, between x and y.
    contact = math.atan2(-g["working_cy"], x - g["working_cx"])
    assert g["working_end"] <= contact <= g["seat_start"]
    return x


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {"endmill": 1, "drill-13-32": 2, "spot-1": 3, "drill-40": 4}
    assert [name for name, _ops in RECIPE.PROGRAMS] == [
        "pd-transgear-removable-01-t12-hub",
        "pd-transgear-removable-02-t12-holes",
        "pd-transgear-removable-03-t18-hub",
        "pd-transgear-removable-04-t18-holes",
        "pd-transgear-removable-05-t24-hub",
        "pd-transgear-removable-06-t24-holes",
        "pd-transgear-removable-07-bore-open",
    ]
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _ops in RECIPE.PROGRAMS)


def test_the_plan_is_an_enrolled_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS
    # The gap pins are shop-made from the owned 5/32 in O1 rod; the minus
    # pin set is owned and the finish's ISO VG 32 machine oil is to buy.
    # The bought wheels have no stock record (the stock list reads their
    # SKUs).
    tools = {t["id"]: t for t in PLAN["tools"]}
    statuses = _statuses()
    assert statuses[tools["gap-pins"]["ref"]] == "to_make"
    assert statuses[tools["pin-gauges"]["ref"]] == "on_hand"
    assert {key for key, status in statuses.items() if status == "to_order"} == {"oil-iso-vg32"}
    assert "stock_refs" not in PLAN


def test_the_tooth_counts_and_blanks_are_the_specs() -> None:
    assert {name.upper(): teeth for name, teeth in RECIPE.WHEELS} == SPEC.TEETH
    plan_text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    for wheel, sku in SPEC.BLANK_SKUS.items():
        assert wheel in PLAN["stock"]
        assert sku not in PLAN["stock"]
        assert sku in plan_text
    p = PLAN["parameters"]
    assert p["blank_x_in"] * IN >= SPEC.outside_dia(24)


def test_the_gap_pins_bear_on_the_flanks_and_stand_proud_of_the_tips() -> None:
    # A pin over the seating curve's diameter bears on both working curves
    # of its gap, so it centres itself there; it stands proud of the tooth
    # tips beside it, so the jaws meet the pins and never a tooth.
    p = PLAN["parameters"]
    pin = p["gap_pin_dia_mm"]
    assert pin == SHOP["tools"]["pd-transgear-removable-gap-pins"]["diameter_mm"]
    for name, teeth in RECIPE.WHEELS:
        centre = _pin_centre(teeth, pin)
        assert p[f"{name}_pin_centre_mm"] == pytest.approx(centre, abs=1e-3)
        assert p[f"{name}_over_pins_mm"] == pytest.approx(2 * centre + pin, abs=1e-3)
        jaw = centre + pin / 2
        g = SPEC.gap_geometry(teeth)
        # The tips either side of the gap, measured toward the jaw.
        tip_reach = g["ra"] * math.cos(g["corner_angle"])
        assert jaw - tip_reach > 0.75  # mm of air between a jaw and a tooth


def test_z0_is_probed_on_a_tooths_flat_land() -> None:
    # Between the tooth's root and its side chamfer, on the tooth nearest
    # +X once the pattern is turned to the gap pins.
    p = PLAN["parameters"]
    ball = SHOP["tools"]["touch-probe-3d"]["diameter_mm"]
    for name, teeth in RECIPE.WHEELS:
        x, y = p[f"{name}_land_x_in"] * IN, p[f"{name}_land_y_in"] * IN
        radius = math.hypot(x, y)
        inner = SPEC.bottom_dia(teeth) / 2
        outer = SPEC.outside_dia(teeth) / 2 - SPEC.CHAMFER_RADIAL
        assert inner + 0.4 < radius < outer - 0.4
        # On a tooth's centreline: a tooth every pitch from the turned +X.
        pitch = 2 * math.pi / teeth
        phase = (math.atan2(y, x) - RECIPE.pattern_turn(teeth)) / pitch
        assert phase == pytest.approx(round(phase), abs=2e-3)
        # The ball clears the hub beside it.
        assert radius - ball / 2 > p[f"{name}_hub_dia_mm"] / 2 + 1.0


def test_the_holes_stand_to_the_teeth_as_drawn_and_clear_the_stacks(ctx) -> None:
    # The model: a tooth on +X, the pin holes on +/-Y. Turned so a gap lies
    # on the work's +Y (pin B), the holes lie on the model Y axis's image,
    # or that line turned on by whole teeth (the same holes to the same
    # teeth), wherever the drill keeps the shop's jaw-clearance floor to the
    # loose parallels under the plate.
    p = PLAN["parameters"]
    floor = cam_nc.jaw_clearance_min_mm()
    d40 = SHOP["tools"]["drill-40"]["diameter_mm"]
    for name, teeth in RECIPE.WHEELS:
        turn = RECIPE.pattern_turn(teeth)
        gap = math.pi / 2 - turn  # the model angle on the work's +Y
        pitch = 2 * math.pi / teeth
        k = (gap - math.pi / teeth) / pitch
        assert k == pytest.approx(round(k), abs=1e-9)
        assert 0 <= -turn < pitch
        (ax, ay), (bx, by) = ctx["wheels"][name]["holes"]
        assert (ax, ay) == pytest.approx((-bx, -by))
        assert math.hypot(ax, ay) == pytest.approx(7.0, abs=2e-3)
        teeth_on = (math.atan2(ay, ax) - (math.pi / 2 + turn)) / pitch
        assert teeth_on == pytest.approx(round(teeth_on), abs=1e-3)
        stack_in = p[f"{name}_pin_centre_mm"] + p["gap_pin_dia_mm"] / 2 - p["parallel_stack_width_mm"]
        assert stack_in - (abs(ay) + d40 / 2) >= floor
    # T18's holes lie on the gap pins' line, T24's on two teeth next to it,
    # both as drawn; T12's are clocked on two teeth, off the parallels.
    assert ctx["wheels"]["t18"]["holes"][0] == pytest.approx([0.0, 7.0])
    (ax, ay), _b = ctx["wheels"]["t12"]["holes"]
    assert abs(math.degrees(math.atan(ay / ax))) == pytest.approx(15.0, abs=1e-2)


def test_the_hub_circles_stay_inside_the_gap_pins_and_the_teeth_and_reach_the_bore(ctx) -> None:
    p = PLAN["parameters"]
    cutter_r = SHOP["tools"]["endmill-carbide-3fl-1-4"]["diameter_mm"] / 2
    for name, teeth in RECIPE.WHEELS:
        wheel = ctx["wheels"][name]
        pin_inner = p[f"{name}_pin_centre_mm"] - p["gap_pin_dia_mm"] / 2
        assert wheel["radii"][0] + cutter_r <= pin_inner - p["pin_clear_mm"] + 2e-3
        # The first circle (and the helix down round it, the cutter's only
        # way to each level) stays inside the root circle: at Z0, or below
        # it after Op 50's shift, the end mill touches no tooth.
        assert wheel["radii"][0] + cutter_r < SPEC.bottom_dia(teeth) / 2 - 0.25
        assert wheel["radii"][-1] - cutter_r < p[f"{name}_bore_mm"] / 2
        assert wheel["radii"][0] + cutter_r > p[f"{name}_hub_dia_mm"] / 2
        steps = [a - b for a, b in zip(wheel["radii"], wheel["radii"][1:])]
        assert all(step == pytest.approx(p["hub_step_mm"], abs=2e-3) for step in steps)
        assert wheel["levels"][-1] == 0.0
        assert wheel["levels"][0] < p[f"{name}_hub_height_mm"] + p["hub_top_allow_in"] * IN
        drops = [a - b for a, b in zip(wheel["levels"], wheel["levels"][1:])]
        assert max(drops) <= p["hub_level_max_in"] * IN + 2e-3
        # The first helix starts in the air over the tallest hub Op 10 passes.
        tallest = p[f"{name}_hub_height_mm"] + p["hub_height_tol_in"] * IN
        assert wheel["top"] > tallest + 0.2


def test_the_hold_meets_the_shops_grip_and_seats_the_plate_flat() -> None:
    p = PLAN["parameters"]
    limits = SHOP["limits"]
    pin_length = p["gap_pin_length_in"] * IN
    grip = p["vise_jaw_height_mm"] - p["parallel_stack_mm"]
    assert grip == pytest.approx(p["pin_grip_mm"], abs=1e-3)
    assert grip >= limits["vise_grip_min_mm"]
    assert grip >= limits["vise_grip_fraction_min"] * pin_length
    # The risers are what the two 6 in sets make: two 1-1/2 in parallels
    # side by side at each jaw, one of each matched pair.
    assert p["parallel_stack_mm"] == pytest.approx(1.5 * IN)
    assert p["parallel_stack_width_mm"] == pytest.approx(2 * p["parallel_thickness_mm"])
    pin = p["gap_pin_dia_mm"]
    for name, teeth in RECIPE.WHEELS:
        jaw = p[f"{name}_pin_centre_mm"] + pin / 2
        inner = jaw - p["parallel_stack_width_mm"]
        # The pin stands wholly on its jaw's pair.
        assert jaw - pin >= inner
        # The plate's flat face (inside the teeth's side chamfers) overlaps
        # each jaw's pair by over 3 mm on every wheel, T12 the least.
        flat = SPEC.outside_dia(teeth) / 2 - SPEC.CHAMFER_RADIAL
        assert flat - inner > 3.0
    # prechips grades the hold on what the jaws grip: the pins.
    hold = PLAN["setups"][0]["vise_hold"]
    assert hold["part_height_mm"] == pytest.approx(pin_length)
    assert hold["moving_jaw_contact"] == "rod"


def test_the_end_mill_is_on_record_as_centre_cutting() -> None:
    # The hub's helical entries ramp across the cutter's centre.
    tool = next(t for t in PLAN["tools"] if t["id"] == "endmill")
    record = stock_bom._shop_equipment.load()["tools"][tool["ref"]]
    assert record["center_cutting"] is True


def test_the_bore_is_drilled_inside_its_band_and_the_bands_hold_the_web() -> None:
    p = PLAN["parameters"]
    lo, hi = FEATURES["features"]["bore"]["dia"]
    # The drawing's 13/32 DRILL THRU: the drill sizes the bore, the mill
    # leaves it 1/64 to take.
    assert lo <= 13 / 32 * IN <= hi
    assert p["bore_mill_mm"] == pytest.approx(25 / 64 * IN, abs=1e-6)
    assert lo < p["bore_open_dia_mm"] < hi
    # The NO-GO pins are the bands' high limits (minus pins: an accepted
    # hole is under them).
    text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    assert "the {{cad.bore_dia_max_in:.3dot}} pin does not" in text
    assert "the {{cad.pin_hole_a_dia_max_in:.3dot}} pin does not" in text
    assert ".411" not in text
    # Drawing note 4: the web left at the bore's and a hole's largest size
    # and the offset's low limit (the guard band keeps every accepted hole
    # inside the drawing's band).
    hole = FEATURES["features"]["pin_hole_a"]
    web = hole["offset"][0] - hi / 2 - hole["dia"][1] / 2
    assert web / IN >= 0.018 - 1e-5


def test_the_offset_reading_states_its_uncertainty_and_accepts_inside_the_band() -> None:
    p = PLAN["parameters"]
    # Each hole is under the next minus pin up (at most its marking, .001
    # over b's), b miked at least .0002 under its marking: each pin sits
    # 0 to (.001 + .0002) / 2 toward the other.
    shift = (0.001 + 0.0002) / 2
    assert p["offset_add_in"] == pytest.approx(shift)
    # Half the two shifts' span, plus .0001 for S and the two pin readings.
    assert p["offset_uncertainty_in"] == pytest.approx(shift + 0.0001)
    # Owner ruling 2026-12-02, Q44 A: the drawing prints .2756 +/-.0015 and
    # the reading is accepted with its uncertainty guarded inside that band.
    low, high = (v / IN for v in FEATURES["features"]["pin_hole_a"]["offset"])
    assert (round(low, 4), round(high, 4)) == pytest.approx((0.2741, 0.2771))
    u = p["offset_uncertainty_in"]
    assert p["offset_accept_min_in"] - u >= round(low, 4) - 1e-9
    assert p["offset_accept_max_in"] + u <= round(high, 4) + 1e-9
    assert (p["offset_accept_min_in"], p["offset_accept_max_in"]) == (0.2748, 0.2764)
    # N-01 holds at the printed band's edge.
    import build_dt_drive_train_assembly as drive

    assert drive.CHAIN_SPIGOT_RADIAL_AIR_ANSI >= drive.CHAIN_RADIAL_AIR_WORST_MIN


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == {name for name, _ops in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("jaw_over_plate_mm", 2.0, "jaw_over_plate_mm"),
        ("parallel_stack_mm", 41.275, "grip"),
        ("pin_grip_mm", 3.67, "pin_grip_mm"),
        ("parallel_stack_width_mm", 3.175, "parallel_stack_width_mm"),
        ("gap_pin_dia_mm", 3.175, "gap_pin_dia_mm"),
        ("gap_pin_over_plate_in", 0.5, "gap_pin_over_plate_in"),
        ("pin_touch_z_in", 0.2, "pin_touch_z_in"),
        ("t12_over_pins_mm", 30.5, "t12_over_pins_mm"),
        ("bore_floor_mm", -2.8, "bore_floor_mm"),
        ("drill_tip_mm", -3.5, "drill_tip_mm"),
        ("drill_tip_below_plate_in", 0.05, "drill_tip_below_plate_in"),
        ("spot_dia_mm", 2.6, "under the drill"),
        ("bore_drill_allow_mm", 1.0, "bore_mill_mm"),
        ("bore_open_dia_mm", 10.5, "bore's band"),
        ("bore_runout_allow_mm", 1.5, "supplied bore's air"),
        ("bore_helix_pitch_mm", 0.508, "bore_helix_pitch_mm"),
        ("bore_drill_tip_mm", -5.0, "bore_drill_tip_mm"),
        ("bore_drill_out_min_in", 0.5, "bore_drill_out_min_in"),
        ("hub_first_woc_mm", 3.0, "hub_first_woc_mm"),
        ("hub_level_mm", 1.2, "hub_level_mm"),
        ("hub_top_allow_in", 0.02, "hub_top_allow_in"),
        ("endmill_out_min_in", 0.4, "endmill_out_min_in"),
        ("drill_out_min_in", 0.5, "drill_out_min_in"),
        ("endmill_feed_per_min_mm", 300.0, "endmill_feed_per_min_mm"),
        ("bore_plunge_feed_mm", 400.0, "bore_plunge_feed_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _seed(ctx: dict, key: str, old: str, new: str) -> dict:
    """``ctx`` with the first line ``old`` of operation ``key`` replaced."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    assert old in lines, (key, old)
    lines[lines.index(old)] = new
    return seeded


@pytest.mark.parametrize(
    ("key", "old", "new", "check"),
    [
        # A hub circle run clockwise: climb round the hub.
        (
            "t24_hub",
            "G3 X-18.940 Y0.000 I-18.940 J0.000 F{feed}",
            "G2 X-18.940 Y0.000 I-18.940 J0.000 F{feed}",
            "cut",
        ),
        # The T12 hub's second level entered over gap pin B instead of on
        # its first circle.
        ("t12_hub", "G1 X6.842 Y0.000 F{feed}", "G1 X0.000 Y10.000 F{feed}", "keep_out"),
        # A hub level rapided down onto the level above.
        ("t18_hub", "G1 Z9.144 F{feed}", "G0 Z9.144", "rapid"),
        # The bore's helix stopped short of its floor.
        (
            "t18_bore",
            "G2 X1.786 Y0.000 Z-3.308 I1.786 J0.000 F{feed}",
            "G2 X1.786 Y0.000 Z-2.000 I1.786 J0.000 F{feed}",
            "bounds",
        ),
        # The 13/32 drill stopped with its lips inside the plate.
        ("t24_bore_drill", "G1 Z-6.408 F{feed}", "G1 Z-3.000 F{feed}", "holes"),
        # A pin hole drilled off the drawn pattern's line.
        ("t24_drill", "G0 X0.914 Y6.940", "G0 X0.000 Y7.000", "holes"),
        # A pin hole's #40 stopped inside the plate.
        ("t12_drill", "G1 Z-4.056 F{feed}", "G1 Z-2.000 F{feed}", "holes"),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    ctx, tmp_path, key, old, new, check
) -> None:
    seeded = _seed(ctx, key, old, new)
    _post(seeded, tmp_path)
    assert {finding.check for finding in _findings(seeded, tmp_path)} >= {check}


def test_the_route_is_one_mill_setup_and_the_bench() -> None:
    assert [s["machine_kind"] for s in PLAN["setups"]] == ["other", "other"]
    mill, bench = PLAN["setups"]
    assert mill["machine_ref"] == "pm-30mv"
    tools = [op.get("tool") for op in mill["operations"] if op.get("tool")]
    # The hub and the bore with the end mill, then the 13/32 drill in the
    # milled bore (never in the supplied one), then the spot and the #40.
    assert tools == ["endmill", "endmill", "drill-13-32", "spot-1", "drill-40"]
    read = next(op for op in bench["operations"] if op.get("tool") == "pin-gauges")
    assert {check["gauge"] for check in read["gauge_checks"]} == {"micrometers", "pin-gauges-minus"}
    hold = mill["vise_hold"]
    p = PLAN["parameters"]
    assert hold["parallel_height_mm"] == "{{process.parallel_stack_mm}}"
    assert p["vise_jaw_height_mm"] == SHOP["workholding"]["vise-pm-6"]["jaw_height_mm"]
    assert p["vise_jaw_width_mm"] == SHOP["workholding"]["vise-pm-6"]["jaw_width_mm"]


def _carved(program: _gcode.Program, rings: list[tuple[tuple[float, float], float]], z: float) -> _gcode.Program:
    """``program`` after rapids at ``z`` that carve, with the program's own
    cutter, the annulus outside each ``(centre, radius)`` ring out to 40 mm
    (radius > 0) or the disc inside it (radius < 0): the box stock becomes
    the part the program meets."""
    cutter_r = SHOP["tools"]["endmill-carbide-3fl-1-4"]["diameter_mm"] / 2
    moves: list[_gcode.Move] = []

    def ring(cx: float, cy: float, r: float) -> None:
        points = [
            (cx + r * math.cos(2 * math.pi * k / 720), cy + r * math.sin(2 * math.pi * k / 720), z)
            for k in range(721)
        ]
        moves.extend(_gcode.Move(_gcode.Motion.RAPID, a, b) for a, b in zip(points, points[1:]))

    for (cx, cy), radius in rings:
        if radius > 0:
            r = radius + cutter_r
            while r < 40.0:
                ring(cx, cy, r)
                r += cutter_r
        else:
            hole = -radius - cutter_r
            moves.append(_gcode.Move(_gcode.Motion.RAPID, (cx, cy, z + 50.0), (cx, cy, z)))
            if hole > 0:
                ring(cx, cy, hole)
    return _gcode.Program(program.path, tuple(moves) + program.moves)


def test_the_hub_files_meet_no_more_than_their_screened_cuts(ctx, tmp_path) -> None:
    # Each hub as the catalogue gives it, cut by its whole file: no level
    # move meets more than the plan's screened widths ("hub first circle"
    # round the first circle, "hub circles" elsewhere, the half turns
    # between circles included) nor stock on both sides (a slot); every
    # move, the helices down round the first circle too, meets at most a
    # level's depth. A helix's width is the first circle's ring, the hub
    # inside its inner edge: "hub first circle"'s by construction.
    _post(ctx, tmp_path)
    p = PLAN["parameters"]
    cutter_r = SHOP["tools"]["endmill-carbide-3fl-1-4"]["diameter_mm"] / 2
    cell = 0.05
    for index, (name, _teeth) in enumerate(RECIPE.WHEELS):
        program = _gcode.read_program(tmp_path / f"{RECIPE.PROGRAMS[2 * index][0]}.nc")
        first = ctx["wheels"][name]["radii"][0]
        assert p[f"{name}_hub_dia_mm"] / 2 - (first - cutter_r) <= p["hub_first_woc_mm"] + 1e-3
        reach = first + cutter_r + 1.0
        stock = ((-reach, reach), (-reach, reach), (0.0, p[f"{name}_hub_height_mm"]))
        carved = _carved(program, [((0.0, 0.0), p[f"{name}_hub_dia_mm"] / 2), ((0.0, 0.0), -p[f"{name}_bore_mm"] / 2)], 0.0)
        cuts = [e for e in _gcode.engagements(carved, stock, cutter_r, cell) if e.axial > cell]
        assert cuts
        helices = 0
        for e in cuts:
            m = e.move
            assert e.axial <= p["hub_level_mm"] + cell, (name, m.line, e.axial)
            if not math.isclose(m.start[2], m.end[2], abs_tol=1e-6):
                helices += 1
                assert m.centre is not None and math.hypot(*m.centre[:2]) < 1e-3, (name, m.line)
                assert math.dist(m.start[:2], m.centre[:2]) == pytest.approx(first, abs=2e-3)
                continue
            on_first = m.centre is not None and math.hypot(*m.centre[:2]) < 1e-3 and math.isclose(
                math.dist(m.start[:2], m.centre[:2]), first, abs_tol=2e-3
            )
            limit = p["hub_first_woc_mm"] if on_first else p["hub_step_woc_mm"]
            assert e.radial <= limit + cell, (name, m.line, e.radial)
            assert e.side != "both", (name, m.line)
        assert helices >= 2 * len(ctx["wheels"][name]["levels"]) - 1


def test_the_bore_helix_meets_no_more_than_its_screened_cut_and_never_plunges(ctx, tmp_path) -> None:
    # The supplied bore centred on the zero and run out bore_runout_allow_mm
    # toward +X: the cutter's centre path stays over that bore's air, so the
    # helix's width is the ring from that bore's nearest wall to the finish
    # circle's outer edge, "bore helix"'s at most; each move meets at most
    # a turn's drop of plate; no straight move feeds down below Z0.
    _post(ctx, tmp_path)
    p = PLAN["parameters"]
    cutter_r = SHOP["tools"]["endmill-carbide-3fl-1-4"]["diameter_mm"] / 2
    cut = next(c for op in PLAN["setups"][0]["operations"] for c in op.get("milling_cuts", ()) if c["name"] == "bore helix")
    plate = FEATURES["features"]["plate_front"]["plane"]["value"]
    radius = ctx["bore_radius"]
    cell = 0.05
    for index, (name, _teeth) in enumerate(RECIPE.WHEELS):
        near_wall = p[f"{name}_bore_mm"] / 2 - p["bore_runout_allow_mm"]
        assert radius < near_wall
        assert radius + cutter_r - near_wall <= cut["radial_woc_mm"] + 1e-4
        program = _gcode.read_program(tmp_path / f"{RECIPE.PROGRAMS[2 * index + 1][0]}.nc").tool_section(0)
        plunges = [
            m for m in program.cutting
            if m.centre is None and m.end[2] < m.start[2] and m.end[2] < 0 and math.dist(m.start[:2], m.end[:2]) < 1e-6
        ]
        assert plunges == [], name
        reach = radius + cutter_r + 1.0
        stock = ((-reach, reach), (-reach, reach), (-plate, 0.0))
        for offset in (0.0, p["bore_runout_allow_mm"]):
            carved = _carved(program, [((offset, 0.0), -p[f"{name}_bore_mm"] / 2)], -plate - 1.0)
            cuts = [e for e in _gcode.engagements(carved, stock, cutter_r, cell) if e.axial > cell]
            assert cuts
            for e in cuts:
                m = e.move
                if math.isclose(m.start[2], m.end[2], abs_tol=1e-6):
                    # A level move meets only what lies under the plate: air.
                    assert m.end[2] + e.axial <= -plate + cell, (name, offset, m.line)
                    continue
                assert m.centre is not None, (name, offset, m.line)
                assert e.axial <= p["bore_helix_pitch_mm"] + cell, (name, offset, m.line, e.axial)


def test_the_bores_arcs_keep_the_settings_chip_load_at_the_cutters_edge(ctx) -> None:
    p = PLAN["parameters"]
    cutter_r = SHOP["tools"]["endmill-carbide-3fl-1-4"]["diameter_mm"] / 2
    for radius, feed in ((ctx["bore_radius"], ctx["bore_feed"]), (ctx["bore_open_radius"], ctx["bore_open_feed"])):
        assert feed * (radius + cutter_r) / radius == pytest.approx(p["endmill_feed_per_min_mm"], rel=2e-3)
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    assert jobs["t12_bore"]["feed"] == pytest.approx(ctx["bore_feed"])
    assert jobs["bore_open"]["feed"] == pytest.approx(ctx["bore_open_feed"])

"""The knob shaft's plan and CAM recipe agree with its model.

``cad/process/pd_transgear_knob_shaft/cam.py`` writes its one-space program
itself; its ``context`` runs here on the drawing's requirement manifest with
no FreeCAD and no SolidWorks, and refuses any plan number that disagrees
with the drawing. The posted program is stood in for by the recipe's own
lines under the grbl post's spindle start, so every check the recipe
declares runs on them, and seeded faults show each check catches what it
guards. The plan's set-up arithmetic (the stations, the touch-offs, the
index, the holds) is recomputed from the drawing and the shop.
"""

from __future__ import annotations

import copy
import math
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _live_centre_tools as tools
import _process_plans
import _shop_equipment
from _test_probe_body import BODY_R_IN, REACH_IN
import cam_nc
import export_features
import pd_transgear_knob_shaft_spec as spec

STEM = "pd_transgear_knob_shaft"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4
P = PLAN["parameters"]
F = FEATURES["features"]
TIPS = F["tips"]
TEETH_SETUP = next(s for s in PLAN["setups"] if isinstance(s.get("indexing"), dict))


def _band_in(values) -> tuple[float, float]:
    lo, hi = values
    return lo / IN, hi / IN


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "knob-shaft.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path, lines: list[str] | None = None, spindle: str = "M3") -> None:
    """The program as the runtime posts it: the grbl preamble, the spindle
    start (no M6: the cutter is on its arbor, touched off), the lines with
    the feeds in in/min, the postamble."""
    tool = ctx["tool"]
    (name, _keys), = RECIPE.PROGRAMS
    text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54", f"{spindle} S{tool['rpm']:g}"]
    text += [line.format(feed=f"{tool['feed']:.3f}", plunge=f"{tool['plunge']:.3f}") for line in (lines or ctx["lines"])]
    text += ["M5", "G17 G90", "M2"]
    (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_the_posted_space_passes_its_checks(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    assert context["teeth"] == spec.TEETH == TEETH_SETUP["indexing"]["positions"]


def test_the_file_cuts_in_g55_selected_before_its_first_move(context) -> None:
    # Setups 4 and 9 zero off the vise: the file's first body line selects
    # G55 (the preamble stays in G54), and no other line changes the offset.
    lines = context["lines"]
    assert lines[0] == "G55"
    assert not {"G54", "G55", "G56", "G57", "G58", "G59"} & {w for line in lines[1:] for w in line.split()}


def test_the_program_runs_on_the_cutter_already_touched_off() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == ()
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["pd-transgear-knob-shaft-01-teeth"]


def test_a_climb_pass_is_caught(context, tmp_path) -> None:
    x0, x1 = (f"X{P[k] * IN:.4f}" for k in ("x_start_in", "x_end_in"))
    swapped = [line.replace(x0, "@").replace(x1, x0).replace("@", x1) for line in context["lines"]]
    _post(context, tmp_path, swapped)
    assert any(f.check in ("passes", "cut") for f in _findings(context, tmp_path))


def test_a_reversed_spindle_is_caught(context, tmp_path) -> None:
    _post(context, tmp_path, spindle="M4")
    assert any(f.check == "cut" for f in _findings(context, tmp_path))


def test_a_deeper_finish_pass_is_caught(context, tmp_path) -> None:
    deep = f"Y{(P['plunge_in'] + 0.002) * IN:.4f}"
    lines = [line.replace(f"Y{P['plunge_in'] * IN:.4f}", deep) for line in context["lines"]]
    _post(context, tmp_path, lines)
    assert any(f.check == "passes" for f in _findings(context, tmp_path))


def test_a_move_off_the_cutters_plane_is_caught(context, tmp_path) -> None:
    lines = [line.replace("Z0.0000", "Z-0.2540") for line in context["lines"]]
    _post(context, tmp_path, lines)
    assert any(f.check == "depth" for f in _findings(context, tmp_path))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("plunge_in", 0.0464),
        ("first_pass_short_in", 0.0005),
        ("od_nominal_in", 0.36),
        ("r_z_in", 1.25),
        ("x_start_in", -0.20),
        ("x_start_in", -0.40),
        ("x_end_in", -0.01),
        ("runout_dia_in", 0.258),
        ("stud_max_in", 0.2575),
        ("rough_plunge_in", 0.050),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 215),
    ],
)
def test_context_refuses_a_plan_number_off_the_drawing(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError):
        _context(plan)


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    # 40:1 worm: 40/15 is two turns and 10 spaces on a 15-hole circle.
    turns, holes = divmod(head["worm_ratio"] * 15 // spec.TEETH, 15)
    assert (turns, holes) == (2, 10)
    assert 15 in head["plate_holes"]["A"]
    instruction = TEETH_SETUP["operations"][0]["instruction"]
    assert "15-hole circle" in instruction and "11 holes" in instruction and "10 hole spaces" in instruction


def test_the_stations_are_the_drawings() -> None:
    """Every DRO station in the plan is the model's, from the faced front end
    (Setup 3), from F (Setup 5) and from R (Setup 6)."""
    front = P["f_z_in"]
    tip = F["front_face"]["station_nominal"] / IN
    assert P["f_z_in"] - P["tip_plane_z_in"] == pytest.approx(tip, abs=1e-6)
    assert P["tip_z_in"] == pytest.approx(tip, abs=1e-6)
    assert P["f_z_in"] - P["neck_z_in"] == pytest.approx(F["neck"]["width_nominal"] / IN, abs=1e-6)
    assert P["r_z_in"] - front == pytest.approx(TIPS["length_nominal"] / IN, abs=1e-6)
    lo, hi = _band_in(F["pinion_rear"]["width"])
    assert lo <= P["r_z_in"] - front <= hi
    # The relief: the knurl's front and the thread's end, from the tip.
    lo, hi = _band_in(F["knurl"]["front_station"])
    assert lo <= tip - P["relief_from_z_in"] <= hi
    lo, hi = _band_in(F["thread"]["end_station"])
    assert lo <= tip - P["relief_to_z_in"] <= hi
    # The relief covers the knurl wheel's overrun: the wheel (3/16 wide)
    # from .005 ahead of F ends inside the relief.
    assert P["relief_from_z_in"] < P["knurl_edge_z_in"] + 0.1875 < P["relief_to_z_in"]
    assert 0 < P["knurl_edge_z_in"] < F["neck"]["width_nominal"] / IN
    # The relief's two plunges cover it with the 1/16 blade.
    assert 2 * P["blade_width_in"] >= P["relief_to_z_in"] - P["relief_from_z_in"]
    # The thread's retract runs inside the relief: the 29° compound carries
    # the point up to .017 toward the chuck at depth, and the bit's flank
    # (60°, .0325 deep) stands .019 beyond the point.
    assert P["thread_retract_start_in"] <= P["relief_to_z_in"]
    assert P["thread_retract_clear_in"] - 0.017 - 0.019 > P["relief_from_z_in"]
    # The crests' pass starts in the relief and ends in the neck.
    assert P["relief_from_z_in"] < P["crest_from_z_in"] < P["relief_to_z_in"]
    assert 0 < P["crest_to_z_in"] < F["neck"]["width_nominal"] / IN
    # The faced length: the stubs, the tip and the overall length.
    rear = F["rear_end"]["length_nominal"] / IN
    assert P["faced_length_in"] - P["f_z_in"] - P["r_z_in"] + front - rear > 0.2
    lo, hi = _band_in(F["rear_end"]["length"])
    assert lo <= P["length_aim_in"] <= hi
    assert P["rear_part_z_in"] > P["length_aim_in"]
    assert P["stub_end_z_in"] == pytest.approx(P["faced_length_in"] - P["r_z_in"], abs=1e-6)


def test_the_aims_are_inside_the_drawing() -> None:
    lo, hi = _band_in(TIPS["dia"])
    assert lo <= P["tips_aim_in"] <= hi
    lo, hi = _band_in(F["thread"]["major"])
    assert lo <= P["stud_min_in"] < P["stud_aim_in"] < P["stud_max_in"] <= hi
    assert P["stud_aim_in"] == pytest.approx(F["knurl"]["blank_dia_ref_mm"] / IN, abs=1e-4)
    lo, hi = _band_in(F["relief"]["dia"])
    assert lo <= P["relief_aim_in"] <= hi
    lo, hi = _band_in(F["neck"]["dia"])
    assert lo <= F["neck"]["nominal_dia"] / IN <= hi
    # The stub lets the chamfer's point reach the minor; the chamfer ends at
    # the thread's basic minor.
    assert P["stub_dia_in"] < P["chamfer_dia_in"]
    assert P["chamfer_dia_in"] == pytest.approx(F["thread"]["minor_basic_mm"] / IN, abs=5e-4)
    assert P["corner_r_max_in"] == pytest.approx(F["neck"]["corner_radius_max"] / IN, abs=1e-6)
    assert P["corner_r_max_in"] == pytest.approx(F["pinion_rear"]["root_radius_max"] / IN, abs=1e-6)
    # The crests over the collar's measured bore b: the drawing's band, no
    # tighter (b is the bore the drawing measures to); the knurl leaves stock.
    lo, hi = _band_in(F["knurl"]["diametral_interference"])
    assert P["crest_over_b_min_in"] == pytest.approx(lo, abs=1e-9)
    assert P["crest_over_b_max_in"] == pytest.approx(hi, abs=1e-9)
    assert P["crest_over_b_min_in"] <= P["crest_over_b_aim_in"] <= P["crest_over_b_max_in"]
    assert P["crest_stock_over_b_in"] > P["crest_over_b_max_in"]
    # The micrometer's reading over the knurl's crests: an odd ridge count
    # bridges two crests with one anvil and reads low by r (1 - cos(pi/n)).
    ridges = round(math.pi * F["knurl"]["blank_dia_ref_mm"] / IN * F["knurl"]["tpi"])
    assert ridges % 2 == 1
    r = F["knurl"]["dia_ref"] / IN / 2
    assert P["crest_read_low_in"] == pytest.approx(r * (1 - math.cos(math.pi / ridges)), abs=1e-4)
    assert P["blank_z_min_in"] - P["face_allowance_in"] >= P["faced_length_in"] + 0.01
    # The chamfers: the AR's R.0157 nose (zeroed by its touches on a face and
    # on the O.D.) cuts a 45° leg r (2 - sqrt 2) short of the DRO's move, so
    # each last pass starts that much farther back: the tip's one leg back on
    # the .247, the rear's at the drawing's nominal leg.
    comp = P["ar_nose_r_in"] * (2 - math.sqrt(2))
    assert P["nose_comp_in"] == pytest.approx(comp, abs=5e-5)
    leg = (P["stud_aim_in"] - P["chamfer_dia_in"]) / 2
    assert P["chamfer_start_z_in"] == pytest.approx(P["tip_z_in"] - leg - P["nose_comp_in"], abs=1e-6)
    lo, hi = _band_in(F["rear_end"]["chamfer"])
    assert P["rear_chamfer_leg_in"] == pytest.approx(F["rear_end"]["chamfer_nominal"] / IN, abs=1e-6)
    assert lo < P["rear_chamfer_leg_in"] < hi
    assert P["rear_chamfer_start_in"] == pytest.approx(P["rear_chamfer_leg_in"] + P["nose_comp_in"], abs=1e-6)
    # The tap: its full thread (two pitches of lead above its point, as the
    # spec sizes the drill) past the drawing's minimum, inside the drill.
    lo, hi = _band_in(F["rear_tap"]["drill_depth"])
    assert lo <= P["drill_depth_in"] <= hi
    assert F["rear_tap"]["thread_depth_min"] / IN < P["tap_mark_in"] - 2 / 56 < P["tap_mark_in"] < lo


def test_the_fit_stays_inside_the_drawings_window() -> None:
    """Q51 C2 and the final bands: cut to mesh with the made MHA-PD-06. The
    first pass stands just short of the fitting window, each deepening keeps
    inside it up to the printed MAX, and the caliper span is a sanity check
    only."""
    plunge_max = TIPS["plunge_max"] / IN
    fit_min = TIPS["plunge_fit_min_mm"] / IN
    assert "plunge_max" in TIPS["requirements"] and "span_ref" in TIPS
    assert P["first_pass_in"] == P["plunge_in"]
    assert P["plunge_in"] == pytest.approx(fit_min - P["first_pass_short_in"], abs=5e-5)
    # The room the traveler states is the window's.
    assert plunge_max - fit_min == pytest.approx(0.0005, abs=5e-5)
    # The first s reaches the window, the next ones step inside it; the
    # window holds at least two of them.
    assert P["plunge_in"] + P["deepen_first_in"] == pytest.approx(fit_min, abs=5e-5)
    assert 2 * P["deepen_in"] < plunge_max - fit_min
    assert P["deepen_mm"] == pytest.approx(P["deepen_in"] * IN, abs=1e-4)
    assert P["plunge_mm"] == pytest.approx(P["plunge_in"] * IN, abs=1e-4)
    # The span the first pass gives (W moves 2 sin 20° per unit of depth from
    # the reference span at the nominal depth) sits inside the sanity band.
    gain = 2 * math.sin(math.radians(20))
    ref = sum(_band_in(TIPS["span_ref"])) / 2
    span = ref + gain * (TIPS["plunge_ref_mm"] / IN - P["plunge_in"])
    assert P["span_check_min_in"] < span < P["span_check_max_in"]


def test_the_cutter_clears_everything_it_runs_over() -> None:
    """The root at the drawing's depth MAX stands over the run-out, the stud
    (the knurl's band is its plain blank: the knurl follows the last
    deepening), the neck and the stub; the cutter's rim stops short of the
    stock behind the run-out and of the jaw faces (Setups 4 and 9) and the
    tailstock's centre."""
    root_r = P["od_nominal_in"] / 2 - TIPS["plunge_max"] / IN
    assert root_r >= F["tips"]["root_dia_min_mm"] / IN / 2
    for dia in (P["runout_dia_in"], P["stud_max_in"], F["neck"]["dia"][1] / IN, P["stub_dia_in"]):
        assert dia / 2 < root_r
    # The drawing's process: the teeth are cut before the band is knurled.
    # The knurl's setup follows every setup that runs the cutter.
    knurl_setup = min(i for i, s in enumerate(PLAN["setups"]) for op in s["operations"] if op.get("tool") == "knurl")
    cutter_setup = max(i for i, s in enumerate(PLAN["setups"]) for op in s["operations"] if op.get("tool") == "cutter")
    assert knurl_setup > cutter_setup
    radius = P["cutter_dia_in"] / 2
    dx = math.sqrt(radius**2 - (radius - (P["blank_x_in"] / 2 - root_r)) ** 2)
    assert P["x_start_in"] - dx > -(P["runout_z_in"] - P["f_z_in"])
    assert P["x_start_in"] - radius > -min(P["s4_out_in"], P["s9_out_in"])
    assert P["x_end_in"] + radius < P["f_z_in"]


def test_the_probe_numbers_are_the_probes() -> None:
    probe = _shop_equipment.load()["cnc"]["touch-probe"]
    radius = P["probe_radius_mm"] / IN
    assert radius == pytest.approx(probe["effective_tip_dia_mm"] / 2 / IN, abs=1e-4)
    # X0 on F's edge: the ball's centre off the axis by probe_y_off_in meets
    # the edge short of the radius the widget's zero holds; the step's offset
    # takes the shortfall back.
    edge = P["od_nominal_in"] / 2
    off = abs(P["probe_y_off_in"])
    assert P["x_probe_short_in"] == pytest.approx(radius - math.sqrt(radius**2 - (off - edge) ** 2), abs=1e-4)
    # The ball's inside edge clears the stud on its way in.
    assert off - radius > P["stud_max_in"] / 2
    # The indicator's axis check runs on the .375, clear of the jaws and the
    # run-out; the traveler gives its place from F ("about 1.00 behind F").
    assert P["check_behind_in"] == pytest.approx(-P["check_x1_in"], abs=1e-9)
    for x in (P["check_x1_in"], P["check_x1_in"] + P["check_dx_in"]):
        assert -P["s4_out_in"] < x - radius and x + radius < -(P["runout_z_in"] - P["f_z_in"])
    # The Y0 touch: the ball on the tips at the teeth's middle, inside F to R.
    teeth = TIPS["length_nominal"] / IN
    assert P["probe_tip_behind_in"] == pytest.approx(-P["x_touch_in"], abs=1e-9)
    assert radius < P["probe_tip_behind_in"] < teeth - radius


def test_the_probe_body_clears_the_chuck_and_the_centre() -> None:
    """The WP-500's body (#4213, `_test_probe_body`): R .827, its face 1.358
    above the ball's centre, 1.258 with the kept clearance. Every touch is at the axis's height, so the BS-0's chuck
    (taken as Ø5.0, rising 2.5 over the axis, its face flush with the jaw
    faces) must stand more than R from the probe's axis, and so must the
    tailstock centre's point (the front stub's end, f_z_in past F) unless
    its 60° cone is still under the reach there."""
    body_r, reach = BODY_R_IN, REACH_IN
    tail = P["f_z_in"]
    # The ball's centre at the X0 touch on F's edge.
    x_touch = P["probe_radius_mm"] / IN - P["x_probe_short_in"]
    assert reach / math.tan(math.radians(30)) > body_r  # the cone alone never reaches it
    for out in (P["s4_out_in"], P["s9_out_in"]):
        for x in (-P["probe_tip_behind_in"], x_touch, P["probe_x_start_in"]):
            assert x - (-out) > body_r
    # X0: the probe's axis off the axis by probe_y_off_in, toward the point.
    for x in (x_touch, P["probe_x_start_in"]):
        assert math.hypot(tail - x, P["probe_y_off_in"]) > body_r


def test_the_z_touch_keeps_the_arbor_nut_beside_the_piece() -> None:
    """The cutter's rim reaches just past the axis (a tooth's flat side over
    the crest) while its centre, where the stub arbor's nut is, stays more
    than the nut's half width plus the piece's radius off the axis."""
    radius = P["cutter_dia_in"] / 2
    rim = P["y_touch_z_in"] + radius
    assert 0 < rim < 0.05
    assert abs(P["y_touch_z_in"]) - P["blank_x_in"] / 2 > 0.6
    # The Y touch starts with the cutter's centre there: its rim clear
    # beside the piece.
    assert P["y_touch_clear_in"] + radius < -(P["od_nominal_in"] / 2 + 0.1)
    # Setup 9's second Z touch runs in Op 440's Y (zero: a tooth's tip on
    # the tips' nominal Ø): the same rim position past the axis.
    assert P["y_touch_z_seated_in"] == pytest.approx(rim + P["od_nominal_in"] / 2, abs=1e-4)


def test_the_holds_are_the_headers() -> None:
    # Setup 3 and 5: the jaw fronts behind the run-out's end; 1.20 in the jaws.
    jaws = P["s3_out_in"] - P["f_z_in"]
    assert jaws > P["runout_z_in"] - P["f_z_in"]
    assert P["faced_length_in"] - P["s3_out_in"] == pytest.approx(1.20, abs=1e-6)
    assert P["s3_out_mm"] == pytest.approx(P["s3_out_in"] * IN, abs=1e-3)
    # Setup 4: F 1.30 from the head's jaws, .73 gripped; the beam's stations.
    grip = P["faced_length_in"] - P["f_z_in"] - P["s4_out_in"]
    assert grip == pytest.approx(0.73, abs=1e-6)
    assert P["jaw_face_mm"] == pytest.approx(grip * IN, abs=1e-3)
    teeth_mid = P["faced_length_in"] - P["f_z_in"] - TIPS["length_nominal"] / IN / 2
    assert P["teeth_station_mm"] == pytest.approx(teeth_mid * IN, abs=1e-3)
    # Setup 6: the jaws on the tips, inside the 4-jaw's grip range.
    lo, _hi = SHOP["workholding"]["chuck-4jaw-6"]["grip_range_mm"]
    assert TIPS["dia"][0] > lo
    assert P["tips_dia_mm"] == pytest.approx(TIPS["dia"][1], abs=1e-4)
    stickout = P["s6_jaw_back_in"] + P["stub_end_z_in"]
    assert P["s6_stickout_mm"] == pytest.approx(stickout * IN, abs=1e-3)
    s6_hold = PLAN["setups"][5]["lathe_hold"]
    assert isinstance(s6_hold, dict)
    assert s6_hold["chuck"] == "chuck-4jaw-6"
    assert s6_hold["stickout_mm"] == "{{process.s6_stickout_mm}}"
    # Setup 7: .12 out on the journal, inside three diameters.
    assert P["s7_out_in"] < 3 * P["journal_dia_mm"] / IN
    assert P["journal_dia_mm"] > SHOP["workholding"]["chuck-3jaw-6"]["grip_range_mm"][0]
    # Setup 9: the journal in the head's jaws, F s9_out_in from them; the
    # beam from the rear end to the front stub's end.
    rear_to_f = TIPS["length_nominal"] / IN + F["rear_end"]["length_nominal"] / IN
    assert P["s9_out_in"] == pytest.approx(rear_to_f - P["s9_grip_in"], abs=0.005)
    assert P["s9_jaw_face_mm"] == pytest.approx(P["s9_grip_in"] * IN, abs=1e-3)
    piece = rear_to_f + P["tip_z_in"] + P["tip_plane_z_in"]
    assert P["s9_piece_length_mm"] == pytest.approx(piece * IN, abs=0.01)
    teeth_mid = F["rear_end"]["length_nominal"] / IN + TIPS["length_nominal"] / IN / 2
    assert P["s9_teeth_station_mm"] == pytest.approx(teeth_mid * IN, abs=0.01)
    # The indicator's axis check on the journal, clear of the jaw faces and of R.
    radius = P["probe_radius_mm"] / IN
    assert P["s9_check_behind_in"] == pytest.approx(-P["s9_check_x1_in"], abs=1e-9)
    for x in (P["s9_check_x1_in"], P["s9_check_x1_in"] + P["s9_check_dx_in"]):
        assert -P["s9_out_in"] < x - radius and x + radius < -TIPS["length_nominal"] / IN
    # The re-pick stands short of the first pass's root.
    assert 0 < P["first_pass_in"] - P["phase_y_in"] < 0.003
    # Setup 10: the front stub's end out of the jaws, the dead centre in it.
    out = rear_to_f - 0.35 + P["tip_z_in"]
    assert P["s10_tip_out_in"] == pytest.approx(out, abs=0.005)
    assert P["s10_out_mm"] == pytest.approx((out + P["tip_plane_z_in"]) * IN, abs=0.05)


def test_the_gear_setting_is_the_cutters() -> None:
    setting = SHOP["settings"]["gear-cutter-48dp-1018"]
    assert setting["tool"] == "gear-cutters-48dp-20pa"
    assert setting["rpm"] == P["cutter_rpm"]
    # prechips' milling feed table starts at .001 in a tooth: 12 teeth.
    assert P["cutter_feed_in_min"] / (P["cutter_rpm"] * 12) >= 0.001


# The live centre of record (fixtures.live-centre-mt3) against each tool's
# point and tailstock-side corner (_live_centre_tools): an op kept on it leaves
# it ROOM_IN, an op given the dead centre leaves it less.
# The straight knurl wheel, 3/16 wide with square sides (knurl.svg's 1/2 x 3/16).
KNURL = tools.Tool(width_in=3 / 16, rise_deg=0)


def _centre_ops() -> dict[str, tuple[tools.Tool, float, float, bool]]:
    """The lathe ops on a centre: (tool, its point's reach past the stub's
    end, its point's radius, on the live centre). Setups 3, 5 and 10 run in
    the front stub (its end F + .970 in Setups 5 and 10), Setup 6 in the rear
    stub."""
    stub_r = P["stub_dia_in"] / 2
    front = P["f_z_in"]
    knurl_r = F["knurl"]["blank_dia_ref_mm"] / IN / 2
    core_r = P["core_dia_in"] / 2
    return {
        "Op 50: the AR tool touched on the faced end's rim": (tools.AR, 0.0, P["bar_dia_mm"] / IN / 2, False),
        "Op 50: the tips turned from the faced end": (tools.AR, 0.0, P["tips_aim_in"] / 2, False),
        "Op 60: the stud turned from the faced end": (tools.AR, 0.0, P["stud_min_in"] / 2, False),
        "Op 70: the front stub turned": (tools.AR, 0.0, stub_r, False),
        "Op 80: the sharp-nose tool touched on the tip's plane at the stud's rim": (
            tools.SHARP_NOSE,
            -P["tip_plane_z_in"],
            P["stud_min_in"] / 2,
            True,
        ),
        "Op 90: the blade touched on F and plunged at R": (
            tools.BLADE,
            -front,
            P["runout_dia_in"] / 2,
            True,
        ),
        "Op 100: the AR tool touched on F's rim": (
            tools.AR,
            -front,
            F["neck"]["dia"][0] / IN / 2,
            True,
        ),
        "Op 210: the relief plunged": (
            tools.BLADE,
            P["relief_to_z_in"] - P["blade_width_in"] - front,
            F["relief"]["dia"][0] / IN / 2,
            True,
        ),
        "Op 220: the chamfer's point clears the tip's face over the stub": (
            tools.AR,
            P["tip_z_in"] - front,
            stub_r,
            True,
        ),
        "Op 230: the bit touched on the tip's plane": (
            tools.THREADING_BIT,
            P["tip_z_in"] - front,
            stub_r,
            True,
        ),
        "Op 240: the bit's passes from over the stub": (
            tools.THREADING_BIT,
            P["thread_start_z_in"] - front,
            stub_r,
            True,
        ),
        "Op 270: the journal roughed from the rear stub's end": (
            tools.AR,
            0.0,
            P["journal_rough_dia_in"] / 2,
            False,
        ),
        "Op 290: the journal finished from the rear stub's end": (
            tools.SHARP_NOSE,
            0.0,
            F["journal"]["nominal_dia"] / IN / 2,
            True,
        ),
        "Op 310: the rear stub parted to its core": (
            tools.BLADE,
            P["rear_part_z_in"] - P["stub_end_z_in"],
            core_r,
            True,
        ),
        "Op 500: the knurl wheel on the band": (
            KNURL,
            P["knurl_edge_z_in"] - front,
            knurl_r,
            True,
        ),
        "Op 510: the crests turned from the relief": (
            tools.SHARP_NOSE,
            P["crest_from_z_in"] - front,
            knurl_r,
            True,
        ),
        "Op 520: the front stub parted to its core": (tools.BLADE, P["tip_z_in"] - front, core_r, True),
    }


@pytest.mark.parametrize("op", sorted(_centre_ops()))
def test_each_op_takes_the_live_centre_where_it_clears(op: str) -> None:
    tool, far, radius, live = _centre_ops()[op]
    room = tools.room_in(tool, far, radius, P["centre_mouth_in"])
    assert (room >= tools.ROOM_IN) == live


# State walk of Setup 7's rear hole, Ops 340-370 (cad/process/README.md,
# "State walk for step order"; Tailstock thrust, standing page, owner ruling
# 2026-12-06). The journal is held snug on the .002 wrap with nothing behind
# it, so the spot's and the #50's thrust may push the shaft in. The walk
# acts the printed ops in order on a model: the faced end's Z, the compound's
# offset, which the two-axis DRO does not see (Op 340 feeds it for the
# chamfer), DRO Z0, Ze, the quill's zero and the hole's floor. It returns
# the hole's depth from the faced end as the printed steps leave it.
REAR_HOLE_SETUP = next(
    s for s in PLAN["setups"] if s["title"].startswith("Lathe, 3-jaw on the journal: the rear end")
)


def _walk_rear_hole(ops: list[dict], spot_push: float = 0.0, drill_push: float = 0.0) -> float:
    depth_aim = P["drill_depth_in"]
    st = {"face": 0.0, "compound": 0.0, "dro0": None, "ze": None, "ze_compound": None}
    depth = None
    for op in ops:
        tool, text = op.get("tool"), op.get("instruction", "")
        if tool == "ar" and "the AR tool's point on the faced end, DRO Z0" in text:
            st["dro0"] = st["face"] - st["compound"]  # the carriage where the tip meets
            if "feed the compound" in text:
                # The chamfer's last pass runs on the compound past its start.
                st["compound"] += P["rear_chamfer_start_in"]
        elif tool == "centre":
            assert st["dro0"] is not None
            st["face"] -= spot_push
            if "write DRO Z down as Ze" in text:
                st["ze"] = st["face"] - st["compound"] - st["dro0"]
                st["ze_compound"] = st["compound"]
        elif tool == "drill":
            assert "its lips on the spot's rim, zero the quill scale" in text and "by hand" in text
            zero = st["face"]
            floor = zero - depth_aim
            st["face"] -= drill_push  # the drill stops at the quill's reading; the end moved
            if "the AR tool's point on the faced end" in text:
                reading = st["face"] - st["compound"] - st["dro0"]
                check = op["inspection"]
                if "The end at Ze" in check:
                    # The compound has not moved since Ze was read.
                    assert st["compound"] == st["ze_compound"]
                    reference = st["ze"]
                else:
                    reference = 0.0  # Op 340's DRO Z0
                s = reference - reading
                if s > 1e-9:
                    assert "drill on" in check
                    floor = min(floor, zero - (depth_aim + s))
            depth = st["face"] - floor
        elif tool == "tap":
            assert depth is not None
    return depth


@pytest.mark.parametrize(
    ("spot_push", "drill_push"),
    [(0.0, 0.0), (0.0, 0.012), (0.012, 0.0), (0.006, 0.006)],
)
def test_the_rear_hole_ends_in_band_whatever_the_thrust_did(spot_push, drill_push) -> None:
    lo, hi = _band_in(F["rear_tap"]["drill_depth"])
    depth = _walk_rear_hole(REAR_HOLE_SETUP["operations"], spot_push, drill_push)
    assert lo - 1e-9 <= depth <= hi + 1e-9, depth


def _seeded_rear_ops(**replace: tuple[str, str, str]) -> list[dict]:
    """Setup 7's ops, ``old`` replaced by ``new`` in ``field`` of the op
    that uses ``tool`` (the keyword) and prints ``old``."""
    ops = copy.deepcopy(REAR_HOLE_SETUP["operations"])
    for tool, (field, old, new) in replace.items():
        op = next(o for o in ops if o.get("tool") == tool and old in o.get(field, ""))
        op[field] = op[field].replace(old, new)
    return ops


@pytest.mark.parametrize(
    ("ops", "spot_push", "drill_push"),
    [
        # Codjiflo r1 on #4199: the end compared with Op 340's DRO Z0 counts the
        # compound's chamfer feed as a push: drilled over.
        (
            _seeded_rear_ops(
                centre=("instruction", "write DRO Z down as Ze", "note nothing"),
                drill=("inspection", "The end at Ze", "The end at Op 340's DRO Z0"),
            ),
            0.0,
            0.0,
        ),
        # The same with the compound held, so only the spot's push, counted
        # twice, drills it over.
        (
            _seeded_rear_ops(
                ar=("instruction", "feed the compound", "hold the compound"),
                centre=("instruction", "write DRO Z down as Ze", "note nothing"),
                drill=("inspection", "The end at Ze", "The end at Op 340's DRO Z0"),
            ),
            0.012,
            0.0,
        ),
        # Before #4199: no re-read after the drill, so a push leaves it short.
        (
            _seeded_rear_ops(
                drill=("instruction", "the AR tool's point on the faced end", "nothing on it"),
            ),
            0.0,
            0.012,
        ),
    ],
)
def test_the_walk_refuses_the_old_rear_hole_steps(ops, spot_push, drill_push) -> None:
    lo, hi = _band_in(F["rear_tap"]["drill_depth"])
    depth = _walk_rear_hole(ops, spot_push, drill_push)
    assert not lo - 1e-9 <= depth <= hi + 1e-9, depth

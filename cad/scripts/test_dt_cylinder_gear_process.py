"""The cylinder gear's plan and CAM recipe agree with its model, its gang
arbor and its cam fixture.

``cad/process/dt_cylinder_gear/cam.py`` writes its two programs itself; its
``context`` runs here on the drawing's requirement manifest with no FreeCAD
and no SolidWorks, and refuses any plan number that disagrees with the
drawing or the arbor. Each posted program is stood in for by the recipe's
own lines under the grbl post's spindle start, so every check the recipe
declares runs on them, and seeded faults show each check catches what it
guards. The plan's set-up arithmetic (the over-pins window from the
drawing's own form, the index, the saw's touch, the cam's phase and throw
reads, the minimum wall) is recomputed from the specs.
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
import _live_centre
import _process_plans
import cam_nc
import draw_dt_cylinder_gear_tl_cam_turning_assembly as cam_sheet
import dt_cone_gear_tl_keyed_arbor_spec as kit
import dt_cylinder_gear_spec as spec
import dt_cylinder_gear_tl_cam_fixture_spec as cam_fixture
import dt_cylinder_gear_tl_gang_arbor_spec as arbor
import export_features
from stock_form_cutter import StockFormProfile

STEM = "dt_cylinder_gear"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4
P = PLAN["parameters"]
TIPS = FEATURES["features"]["tips"]
TEETH_FILE, NOTCH_FILE = (name for name, _keys in RECIPE.PROGRAMS)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "gear.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path, name: str, lines: list[str] | None = None, spindle: str = "M3") -> None:
    """One program as the runtime posts it: the grbl preamble, the spindle
    start (no M6: the tool is mounted and touched off), the lines with the
    feeds in in/min, the postamble."""
    tool = ctx["tools"][name]
    text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54", f"{spindle} S{tool['rpm']:g}"]
    text += [line.format(feed=f"{tool['feed']:.3f}", plunge=f"{tool['plunge']:.3f}") for line in (lines or ctx["lines"][name])]
    text += ["M5", "G17 G90", "M2"]
    (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _post_all(ctx: dict, out: Path) -> None:
    for name in (TEETH_FILE, NOTCH_FILE):
        _post(ctx, out, name)


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_the_posted_programs_pass_their_checks(context, tmp_path) -> None:
    _post_all(context, tmp_path)
    assert _findings(context, tmp_path) == []
    assert context["teeth"] == spec.TEETH == PLAN["setups"][4]["indexing"]["positions"] == 120


def test_each_file_cuts_in_g55_selected_before_its_first_move(context) -> None:
    # Setup 5's zeros are off the vise: each file's first body line selects
    # G55 (the preamble stays in G54), and no other line changes the offset.
    for lines in context["lines"].values():
        assert lines[0] == "G55"
        assert not {"G54", "G55", "G56", "G57", "G58", "G59"} & {w for line in lines[1:] for w in line.split()}


def test_the_programs_run_on_tools_already_touched_off() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == ()
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["dt-cylinder-gear-01-teeth", "dt-cylinder-gear-02-notch"]
    tools = {t["id"] for t in PLAN["tools"]}
    assert set(RECIPE.CAM_TOOLS) <= tools


def test_a_climb_pass_is_caught(context, tmp_path) -> None:
    x0, x1 = (f"X{P[k] * IN:.4f}" for k in ("x_start_in", "x_end_in"))
    swapped = [line.replace(x0, "@").replace(x1, x0).replace("@", x1) for line in context["lines"][TEETH_FILE]]
    _post_all(context, tmp_path)
    _post(context, tmp_path, TEETH_FILE, swapped)
    assert any(f.check in ("passes", "cut") for f in _findings(context, tmp_path))


def test_a_reversed_spindle_is_caught(context, tmp_path) -> None:
    _post_all(context, tmp_path)
    _post(context, tmp_path, NOTCH_FILE, spindle="M4")
    assert any(f.check == "cut" for f in _findings(context, tmp_path))


def test_a_deeper_finish_pass_is_caught(context, tmp_path) -> None:
    deep = f"Y{(P['plunge_in'] + 0.002) * IN:.4f}"
    lines = [line.replace(f"Y{P['plunge_in'] * IN:.4f}", deep) for line in context["lines"][TEETH_FILE]]
    _post_all(context, tmp_path)
    _post(context, tmp_path, TEETH_FILE, lines)
    assert any(f.check == "passes" for f in _findings(context, tmp_path))


def test_a_deeper_notch_is_caught(context, tmp_path) -> None:
    deep = f"Y{(P['notch_in'] + 0.02) * IN:.4f}"
    lines = [line.replace(f"Y{P['notch_in'] * IN:.4f}", deep) for line in context["lines"][NOTCH_FILE]]
    _post_all(context, tmp_path)
    _post(context, tmp_path, NOTCH_FILE, lines)
    assert any(f.check == "passes" for f in _findings(context, tmp_path))


def test_a_move_off_the_tools_plane_is_caught(context, tmp_path) -> None:
    lines = [line.replace("Z0.0000", "Z-0.2540") for line in context["lines"][TEETH_FILE]]
    _post_all(context, tmp_path)
    _post(context, tmp_path, TEETH_FILE, lines)
    assert any(f.check == "depth" for f in _findings(context, tmp_path))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("plunge_in", 0.047),
        ("plunge_in", 0.0455),
        ("notch_in", 0.14),
        ("rim_end_in", 2.9),
        ("rough_plunge_in", 0.03),
        ("x_start_in", 0.01),
        ("x_start_in", -0.25),
        ("x_start_in", -0.6),
        ("saw_x_start_in", -0.06),
        ("x_end_in", 2.8),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 215),
        ("saw_rpm", 323),
        ("cutter_feed_in_min", 2.0),
        ("tailstock_half_in", 1.3),
    ],
)
def test_context_refuses_a_plan_number_off_the_drawing(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError):
        _context(plan)


def _pin_over_tip(plunge_in: float, od_in: float, pin_in: float) -> float:
    """How far one pin in a space stands over the tips' circle, on the
    drawing's own #2 form (stock_form_cutter) cut ``plunge_in`` deep from
    ``od_in``'s tips: the pin's centre on the space's centreline where it
    stands its radius off the flank."""
    base = spec.STOCK_FORM
    shift = (od_in * IN / 2 - base.blank_radius_mm) - (plunge_in * IN - base.plunge_mm)
    form = StockFormProfile(spec.TEETH, spec.CUTTER_TEMPLATE, od_in * IN / 2, spec.CUTTER_RADIAL_TRANSLATION_MM + shift)
    lo_u, hi_u = form.flank_parameter_min, form.flank_parameter_max
    flank = [form.flank_point(lo_u + (hi_u - lo_u) * k / 3000, 1) for k in range(3001)]
    radius = pin_in * IN / 2

    def clearance(r: float) -> float:
        return min(math.hypot(x - r, y) for x, y in flank)

    lo, hi = form.root_radius_min_mm, form.blank_radius_mm + 2.0
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if clearance(mid) < radius else (lo, mid)
    centre = (lo + hi) / 2
    # The pin bears on the flank below the tips, not on their corner.
    contact = min(flank, key=lambda p: math.hypot(p[0] - centre, p[1]))
    assert math.hypot(*contact) < form.blank_radius_mm - 0.1
    return (centre + radius) / IN - od_in / 2


def _pins_less_od(plunge_in: float, od_in: float, pins_in: tuple[float, float]) -> float:
    """Over one pin in each of two opposite spaces less the O.D."""
    return sum(_pin_over_tip(plunge_in, od_in, pin) for pin in pins_in)


def test_the_over_pins_window_holds_the_plunge_band() -> None:
    lo, hi = (v / IN for v in TIPS["plunge"])
    od = TIPS["nominal_dia"] / IN
    # The pair is two pins the shop owns: the minus sets' .040 and .041
    # (one pin a size; owner ruling 2026-12-20, #4688), on Op 290's Tools row.
    sets = SHOP["tools"]["pin-gauges-minus"]["description"]
    assert ".011-.500" in sets and "minus" in sets
    assert {t["id"]: t["ref"] for t in PLAN["tools"]}["pins"] == "pin-gauges-minus"
    assert (P["pin_a_in"], P["pin_b_in"]) == (0.04, 0.041)
    # The window is taken at each minus pin's middle size (.0000/-.0002).
    pins = (P["pin_a_in"] - 0.0001, P["pin_b_in"] - 0.0001)
    shallow, deep = _pins_less_od(lo, od, pins), _pins_less_od(hi, od, pins)
    # 2:1 with the plunge, and no matter the O.D.
    assert shallow - deep == pytest.approx(2 * (hi - lo), abs=2e-5)
    assert _pins_less_od(lo, od - 0.004, pins) == pytest.approx(shallow, abs=2e-5)
    assert P["depth_gain"] == 2.0
    # Each pin .0001 either way of its middle moves the reading under .0004,
    # under .0002 of plunge: a tenth of the drawing's band.
    for step in (-0.0001, 0.0001):
        moved = abs(_pins_less_od(lo, od, (pins[0] + step, pins[1] + step)) - shallow)
        assert 0.0003 < moved < 0.0004
        assert moved / P["depth_gain"] < (hi - lo) / 10
    assert P["pins_less_od_min_in"] == pytest.approx(deep, abs=1e-4)
    assert P["pins_less_od_max_in"] == pytest.approx(shallow, abs=1e-4)
    assert P["pins_less_od_aim_in"] == pytest.approx((P["pins_less_od_min_in"] + P["pins_less_od_max_in"]) / 2, abs=1e-4)
    assert P["pins_less_od_min_mm"] == pytest.approx(P["pins_less_od_min_in"] * IN, abs=1e-5)
    assert P["pins_less_od_max_mm"] == pytest.approx(P["pins_less_od_max_in"] * IN, abs=1e-5)
    # The plan's aim plunge is the band's middle; the first run reads
    # .004 shallow at 2:1 over the aim.
    assert P["plunge_in"] == pytest.approx((lo + hi) / 2, abs=1e-4)
    first = _pins_less_od(P["plunge_in"] - P["first_run_shallow_in"], od, pins)
    assert P["pins_first_in"] == pytest.approx(first, abs=2e-4)


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    assert P["index_circle"] in head["plate_holes"]["A"]
    assert head["worm_ratio"] * P["index_circle"] / spec.TEETH == P["index_holes"]
    # Opposite space: half the teeth, whole crank turns.
    assert head["worm_ratio"] * (spec.TEETH // 2) / spec.TEETH == P["opposite_turns"]


def test_the_gang_is_the_arbors() -> None:
    assert P["gang"] == arbor.GANG
    assert P["quantity"] == arbor.SET_SIZE
    assert P["standoff_min_in"] == pytest.approx(arbor.CHUCK_STANDOFF_SET / IN, abs=1e-6)
    assert P["standoff_max_in"] == pytest.approx(arbor.STANDOFF / IN, abs=1e-6)
    assert P["grip_min_in"] == pytest.approx(arbor.CHUCK_GRIP_MIN / IN, abs=1e-6)
    assert P["grip_dia_in"] == pytest.approx(arbor.GRIP_DIA / IN, abs=1e-6)
    assert P["arbor_end_in"] == pytest.approx(arbor.ARBOR_END / IN, abs=1e-6)
    assert P["gang_out_in"] == pytest.approx(P["standoff_max_in"] + P["arbor_end_in"], abs=1e-6)
    assert P["nut_torque_in_lb"] == arbor.NUT_TORQUE_IN_LB
    assert P["collar_dia_in"] == pytest.approx(arbor.COLLAR_DIA / IN, abs=1e-6)
    assert P["arbor_tir_in"] == pytest.approx(arbor.MOUNT_RUNOUT_READING_MM / IN, abs=1e-6)
    assert P["relief_min_mm"] == pytest.approx(arbor.RELIEF_DIA, abs=1e-3)
    assert P["jaw_air_in"] == pytest.approx(arbor.JAW_AIR / IN, abs=1e-6)
    # The saw's reach sets the standoff: its centre at the overrun.
    assert P["saw_x_start_in"] == pytest.approx(-arbor.CUTTER_OVERRUN / IN, abs=1e-6)
    assert P["saw_dia_in"] == pytest.approx(2 * arbor.NOTCH_SAW_RADIUS / IN, abs=1e-6)
    assert P["saw_width_in"] == pytest.approx(arbor.NOTCH_SAW_WIDTH / IN, abs=1e-6)
    # The deflection spread stays under half the plunge band.
    lo, hi = (v / IN for v in TIPS["plunge"])
    assert arbor.DEFLECTION_SPREAD_IN < (hi - lo) / 2


def test_the_beam_is_the_arbor_in_brass() -> None:
    assert P["beam_start_mm"] == pytest.approx(-P["standoff_max_in"] * IN, abs=1e-3)
    assert P["beam_end_mm"] == pytest.approx(P["arbor_end_in"] * IN, abs=1e-3)
    moduli = 207.0 / 103.0  # prechips materials.steel_1018 / materials.brass
    assert P["beam_brass_equiv_dia_mm"] == pytest.approx(arbor.SEAT_DIA * moduli**0.25, abs=1e-3)
    assert P["rim_end_mm"] == pytest.approx(P["rim_end_in"] * IN, abs=1e-3)


def test_the_saws_touch_is_a_tip_beside_the_space() -> None:
    tip_r = TIPS["nominal_dia"] / IN / 2
    half = math.pi / spec.TEETH
    assert P["saw_touch_z_in"] == pytest.approx(tip_r * math.sin(half), abs=1e-4)
    assert P["saw_tip_drop_in"] == pytest.approx(tip_r * (1 - math.cos(half)), abs=1e-4)
    assert spec.NOTCH_PHASE_DEG == pytest.approx(math.degrees(half))
    assert P["notch_pin_in"] <= spec.NOTCH_WIDTH / IN + 1e-9


def test_the_boss_holds_the_cam() -> None:
    cam = FEATURES["features"]["cam"]
    reach = max(cam["throw"]) / IN + max(cam["dia"]) / IN / 2
    assert P["boss_dia_in"] / 2 - reach >= 0.015
    assert P["boss_dia_mm"] == pytest.approx(P["boss_dia_in"] * IN, abs=1e-3)
    thickness = FEATURES["features"]["cam_face"]["thickness_nominal"] / IN
    width = FEATURES["features"]["web_face"]["width_nominal"] / IN
    assert P["boss_length_in"] == pytest.approx(thickness - width, abs=1e-4)
    assert P["boss_length_min_mm"] == pytest.approx(P["boss_length_min_in"] * IN, abs=1e-4)
    # The drill's full diameter through the faced slice.
    faced = P["slice_in"] - P["face_allowance_in"]
    point = 0.3594 / 2 / math.tan(math.radians(59))
    assert P["drill_depth_in"] > faced + point


def test_the_wall_holds_at_the_drawings_limits() -> None:
    cam = FEATURES["features"]["cam"]
    bore = FEATURES["features"]["bore"]
    wall = min(cam["dia"]) / 2 - max(cam["throw"]) - max(bore["dia"]) / 2
    assert wall >= cam["wall_min"] - 1e-6


def test_the_phase_and_throw_reads_are_the_drawings() -> None:
    cam = FEATURES["features"]["cam"]
    throw = cam["throw_nominal"] / IN
    lobe = cam["lobe_to_notch_deg"]
    tol = 0.7
    assert P["phase_drop_min_in"] >= throw * math.sin(math.radians(lobe - tol)) - 1e-6
    assert P["phase_drop_max_in"] <= throw * math.sin(math.radians(lobe + tol)) + 1e-6
    assert P["throw_swing_min_in"] == pytest.approx(2 * min(cam["throw"]) / IN, abs=1e-4)
    assert P["throw_swing_max_in"] == pytest.approx(2 * max(cam["throw"]) / IN, abs=1e-4)
    bore_r = (sum(FEATURES["features"]["bore"]["dia"]) / 2) / IN / 2
    assert P["axis_below_mandrel_in"] == pytest.approx(bore_r, abs=1e-4)
    assert P["notch_pin_below_mandrel_in"] == pytest.approx(bore_r - P["phase_pin_in"] / 2, abs=1e-4)
    assert P["cam_aim_in"] == pytest.approx(sum(cam["dia"]) / 2 / IN, abs=1e-4)


def test_the_cam_fixture_steps_are_the_sheets() -> None:
    text = PLAN["setups"][6]["holding"]
    assert f"steps {cam_sheet.GRIP_STEP - 1}–{len(cam_sheet._KIT)}" in text
    assert f"steps {cam_sheet.FIRST_GEAR_STEP}–{len(cam_sheet.STEPS) - 3}" in text
    assert f"TL-00 step {cam_sheet.ENGAGE_STEP + 1}'s hand-snug hex-key wording" in text
    assert "SNUG BY HAND" in cam_sheet.STEPS[cam_sheet.ENGAGE_STEP]
    assert cam_sheet.STEPS[len(cam_sheet.STEPS) - 3].startswith("TURN THE CAM")
    assert f"steps 1–{cam_sheet.GRIP_STEP - 2} at the bench" in PLAN["notes"][0]["rows"][0][1]
    finish = PLAN["setups"][6]["operations"][1]["instruction"]
    assert f"steps {len(cam_sheet.STEPS) - 1}–{len(cam_sheet.STEPS)} of the sheet" in finish
    reset = PLAN["setups"][7]["operations"][0]["inspection"]
    assert f"steps {cam_sheet.THROW_ZERO_STEP}–{len(cam_sheet._KIT)}" in reset
    phase = PLAN["setups"][7]["operations"][1]["inspection"]
    assert f"steps {cam_sheet.PIN_STAND_STEP}–{cam_sheet.GRIP_STEP - 2}" in phase


def test_the_keyed_kit_lends_collar_and_nut() -> None:
    assert arbor.COLLAR_DIA == kit.COLLAR_DIAS[-1]
    assert arbor.NUT_TORQUE_IN_LB == P["nut_torque_in_lb"]


def test_the_rims_pass_clears_the_live_centre() -> None:
    """Setup 4's AR pass over the ten rims, which starts nearest the arbor's
    tail end, against the live centre of record (fixtures.live-centre-mt3)
    seated in the gang arbor's tail centre: the tool, its 3/8 holder under a
    60° TCGT for brass (insert-tcgt-21-51-hal) rising 30° behind its point, leaves it
    .03 or more."""
    centre = _live_centre.load()
    gang = tomllib.loads(_process_plans.plan_path("dt_cylinder_gear_tl_gang_arbor").read_text(encoding="utf-8"))
    mouth = gang["parameters"]["centre_mouth_in"]
    point = P["x_end_in"] - P["arbor_end_in"]
    assert centre.tool_clearance_in(point, TIPS["dia"][0] / IN / 2, 3 / 8, 30.0, mouth) >= 0.03


def test_the_gear_hanging_in_the_v_blocks_clears_the_plate() -> None:
    # Setups 6 and 8 read the mandrel's top at mandrel_top_min_in or over
    # before the first gear: the largest tips hang clear of the plate.
    tips_r = max(TIPS["dia"]) / IN / 2
    assert P["mandrel_top_min_in"] - P["axis_below_mandrel_in"] - tips_r >= 0.03
    assert P["mandrel_top_min_mm"] == pytest.approx(P["mandrel_top_min_in"] * IN, abs=1e-6)


def _walk_chucking_1(slip_per_tool_in: float) -> list[tuple[str, dict]]:
    """State walk of Setup 2 (README "State walk for step order"): the slice
    on its sawn rim with nothing behind it, so every tool fed from the
    tailstock may push it ``slip_per_tool_in`` further back into the jaws.
    Act each printed op's Work cell in order on the state and check its
    preconditions: the bore opened only after the cam face is faced (Z0);
    the boss and web face cut from a Z0 touched again after the last push,
    and only once the bore is reamed (so the web face is cut square to the
    bore whatever the push did); the slip read at that touch stops the op,
    ahead of Z0 and the cut, when it is past the printed limit. Return (op
    tool, state) per op acted."""
    ops = PLAN["setups"][1]["operations"]
    state = {"faced": False, "slice_back": 0.0, "z0_true": False, "bore": False, "web_face": False, "scrap": False}
    trace = []
    for op in ops:
        tool, text = op.get("tool"), op.get("instruction", "")
        if tool in {"centre", "pilot", "drill", "reamer"}:
            assert state["faced"] and not state["web_face"], tool
            state["slice_back"] += slip_per_tool_in
            state["z0_true"] = False
            state["bore"] = state["bore"] or tool == "reamer"
        elif tool == "ar" and text.startswith("Face the out face"):
            state["faced"] = state["z0_true"] = True
        elif tool == "ar" and "the web face" in text:
            assert state["bore"]
            touch = text.index("touch the AR lightly on the cam face")
            gate = text.index("−{{process.slip_max_in:.3dot}}: stop")
            assert touch < gate < text.index("set Z0 there") < text.index("Turn the boss")
            if state["slice_back"] > P["slip_max_in"] + 1e-9:
                state["scrap"] = True
                trace.append((tool, dict(state)))
                break
            state["z0_true"] = True
            state["web_face"] = True
        trace.append((tool, dict(state)))
    return trace


def test_chucking_1_cuts_the_web_face_after_the_push() -> None:
    """Tailstock thrust (standing page; owner ruling 2026-12-06): Setup 2 opens
    the bore before the web face and touches the cam face again, so a push
    that slid the slice back is taken up before the web face is cut. Within
    the limit the walk ends with the web face cut from a true Z0; past it the
    op stops before the cut and the slice is scrapped, and the limit leaves
    the jaw fronts clear of the web face's cut."""
    pushes = sum(op.get("tool") in {"centre", "pilot", "drill", "reamer"} for op in PLAN["setups"][1]["operations"])
    for slip in (0.0, 0.001, P["slip_max_in"] / pushes):
        _, end = _walk_chucking_1(slip)[-1]
        assert end["web_face"] and end["z0_true"] and not end["scrap"], slip
    _, end = _walk_chucking_1(P["slip_max_in"] / pushes + 0.002)[-1]
    assert end["scrap"] and not end["web_face"]
    jaw_room = P["s1_out_in"] - P["face_allowance_in"] - P["boss_length_in"] - P["slice_taper_max_in"]
    assert jaw_room - P["slip_max_in"] >= 0.015
    # The pilot is light: the 23/64 opens a hole its chisel edge spans.
    pilot = next(op for op in PLAN["setups"][1]["operations"] if op.get("tool") == "pilot")
    assert pilot["cut_diameter_mm"] / IN > 0.18 * (23 / 64)


def test_cam_fixture_clamp_friction_and_setup_guards() -> None:
    """Issue #3932: TL-00 clamp friction at the Setup 7 torque-driver setting
    carries the cut (not the Ø.0375 clock pin) using a genuine lower-bound
    preload while staying under the spec's upper-bound retention/bearing torque,
    notched-space tooth-tip break stays <= .003, Z0 is touched on each gear's
    own web face, and the back face and notched tooth space are wiped clean of
    brass chips before seating."""
    assert cam_fixture.CUT_TURNS_GEAR_CLOCKWISE
    t_clamp_in_lb = float(P["cam_clamp_torque_in_lb"])
    assert 10.0 <= t_clamp_in_lb <= cam_fixture.CLAMP_TORQUE_IN_LBF
    # Lower-bound preload at conservative dry nut factor K = 0.25 (Shigley
    # Table 8-15 dry unplated 0.20 + upper scatter bound) and bore-edge friction
    # at μ = 0.15 (conservative under Machinery's Handbook lubricated brass-on-
    # steel 0.19 used in gang arbor C-16).
    k_max = 0.25
    d_screw_in = cam_fixture.SCREW.major_dia / IN
    preload_min_lbf = t_clamp_in_lb / (k_max * d_screw_in)
    mu_min = 0.15
    r_bore_in = cam_fixture.GEAR_BORE_MAX / 2.0 / IN
    friction_min_in_lb = mu_min * preload_min_lbf * r_bore_in

    setup7 = PLAN["setups"][6]
    rough_cut = setup7["operations"][0]["turning_cuts"][0]
    finish_cut = setup7["operations"][1]["turning_cuts"][0]
    r_boss_in = P["boss_dia_in"] / 2.0
    r_cam_arm_in = (spec.CAM_DIA / 2.0 + spec.ECCENTRICITY) / IN

    # Unit power 0.50 hp*min/in^3 = 198,000 lbf/in^2 for brass (Machinery's
    # Handbook Table 3a, same basis as gang arbor C-15).
    kc_brass_bound = 198_000.0
    a_rough = rough_cut["max_radial_doc_mm"] / IN
    f_rough = rough_cut["feed_mm_rev"] / IN
    t_rough_bound = kc_brass_bound * a_rough * f_rough * r_boss_in
    assert friction_min_in_lb > t_rough_bound

    a_finish = finish_cut["max_radial_doc_mm"] / IN
    f_finish = finish_cut["feed_mm_rev"] / IN
    t_finish_bound = kc_brass_bound * a_finish * f_finish * r_cam_arm_in
    assert friction_min_in_lb > t_finish_bound

    deburr = PLAN["setups"][5]["operations"][0]["instruction"]
    assert ".003 max" in deburr and "notched space" in deburr
    assert "torque-driver" in setup7["uses"]
    assert "{{process.cam_clamp_torque_in_lb:g}} in-lb dry" in setup7["holding"]
    assert "back face" in setup7["holding"] and "notched tooth space" in setup7["holding"]
    assert "each gear's own web face" in setup7["zero"]["z"]
    assert "each gear's own web face" in setup7["operations"][0]["instruction"]
    assert "tool in front" in setup7["operations"][0]["instruction"]
    assert "Spindle forward only" in setup7["operations"][0]["instruction"]
    assert "each gear's own web face" in setup7["operations"][1]["instruction"]


def test_running_sum_aim_clamp_stays_inside_thickness_band() -> None:
    """Issue #4116: Setup 3's running-sum aim is clamped inside the .2990-.3010
    thickness band so a three-point mean does not sit on the .2990 scrap floor."""
    lo, hi = (v / IN for v in FEATURES["features"]["cam_face"]["thickness"])
    nom = FEATURES["features"]["cam_face"]["thickness_nominal"] / IN
    aim_lo = P["thickness_aim_min_in"]
    aim_hi = P["thickness_aim_max_in"]
    assert aim_lo == pytest.approx(nom - 0.0005, abs=1e-6)
    assert aim_hi == pytest.approx(nom + 0.0005, abs=1e-6)
    assert lo < aim_lo < nom < aim_hi < hi
    note = dict(PLAN["notes"][0]["rows"])["Gear numbers"]
    assert "{{process.thickness_aim_min_in:.4dot}}–{{process.thickness_aim_max_in:.4dot}}" in note


def _operation(op_id: str) -> dict:
    return next(op for setup in PLAN["setups"] for op in setup["operations"] if op["id"] == op_id)


THICKNESS_READINGS = ["T1", "T2", "T3", "Rim 1", "Rim 2", "Rim 3"]


def _tenths(cell: str) -> int:
    return round(float(cell) * 10_000)


def _write_in(row: dict[str, str], values: dict[str, str]) -> None:
    for column, value in values.items():
        assert row[column] == "____", f"{column} is no blank: {row[column]!r}"
        row[column] = value


def _aim(sum_tenths: int) -> int:
    """The printed rule: .3000 less the sum, held inside the plan's limits."""
    low, high = round(P["thickness_aim_min_in"] * 10_000), round(P["thickness_aim_max_in"] * 10_000)
    return min(high, max(low, 3000 - sum_tenths))


def test_thickness_card_filled_from_a_worked_example() -> None:
    """The thickness card takes gears 0-19 in order and its All 20 sum starts
    the replacement card, which is a table of its own (#4731 DT-12)."""
    table = _operation("face-back-to-thickness")["table"]
    card = [dict(zip(table["columns"], row, strict=True)) for row in table["rows"]]
    assert [row["Gear"] for row in card] == [*map(str, range(20)), "All 20"]
    assert all(card[0][column] == "____" for column in THICKNESS_READINGS)

    # Each gear's three readings, tenths over or under its own aim.
    misses = [(4, 3, 5), (2, 2, 2), (12, 12, 12), (0, 0, 0), (-1, 0, 1), (-3, -3, -3)] + [(0, 0, 0)] * 14
    total = 0
    for row, miss in zip(card, misses):
        aim = _aim(total)
        if row["Gear"] == "0":
            assert (_tenths(row["Sum before"]), _tenths(row["Aim"])) == (total, aim)
        else:
            _write_in(row, {"Sum before": f"{total / 10_000:+.4f}", "Aim": f"{aim / 10_000:.4f}"})
        readings = [aim + m for m in miss]
        mean = sum(readings) // 3
        _write_in(row, {f"T{n}": f"{r / 10_000:.4f}" for n, r in enumerate(readings, 1)})
        _write_in(row, {"Rim 1": ".118", "Rim 2": ".118", "Rim 3": ".119"})
        _write_in(row, {"Mean": f"{mean / 10_000:.4f}", "Mean − .3000": f"{(mean - 3000) / 10_000:+.4f}"})
        total += mean - 3000
    _write_in(card[20], {"Sum before": f"{total / 10_000:+.4f}"})

    # Worked by hand: gear 0 runs +.0004, so gear 1 aims .2996 and runs .0002
    # over it; gear 2 aims .2998 and runs .0012 over (.3010, the band's top), so
    # .0012 is owed and gears 3 and 4 take back .0005 each.
    by_hand = {1: (4, 2996), 2: (2, 2998), 3: (12, 2995), 4: (7, 2995), 5: (2, 2998), 6: (-3, 3003)}
    for gear, (before, aim) in by_hand.items():
        assert (_tenths(card[gear]["Sum before"]), _tenths(card[gear]["Aim"])) == (before, aim), gear
    assert not any("____" in row.values() for row in card)
    assert _tenths(card[20]["Sum before"]) == 0  # the stack is 6.0000

    # Gears 3 (.2995) and 14 scrapped later: their replacements bring the sum back.
    table = _operation("replacement-aim")["table"]
    spare = [dict(zip(table["columns"], row, strict=True)) for row in table["rows"]]
    assert len(spare) >= P["gang"]  # a scrapped load is ten replacements
    others = total - sum(_tenths(card[gear]["Mean − .3000"]) for gear in (3, 14))
    assert others == 5
    for row, gear, miss in ((spare[0], 3, 1), (spare[1], 14, 0)):
        aim = _aim(others)
        mean = aim + miss
        _write_in(row, {"Gear": str(gear), "Sum of the others": f"{others / 10_000:+.4f}", "Aim": f"{aim / 10_000:.4f}"})
        _write_in(row, {f"T{n}": f"{mean / 10_000:.4f}" for n in (1, 2, 3)} | {f"Rim {n}": ".118" for n in (1, 2, 3)})
        _write_in(row, {"Mean": f"{mean / 10_000:.4f}", "Mean − .3000": f"{(mean - 3000) / 10_000:+.4f}"})
        others += mean - 3000
    assert (_tenths(spare[0]["Aim"]), _tenths(spare[1]["Aim"])) == (2995, 2999)
    assert others == 0


def test_index_cards_follow_the_head_round_the_gang() -> None:
    """Each load's card walked with the dividing head: the trial spaces are
    apart from the circuit, whose boxes run in the order the head brings the
    spaces round, one index each, and only spaces 1 and 61 are run twice."""
    box = re.compile(r"☐\s*(?:space\s)?(\d+)")
    cards = []
    for load, gears in ((1, "Gears 0–9"), (2, "Gears 10–19")):
        table = _operation(f"index-card-load-{load}")["table"]
        assert table["columns"][0] == gears
        rows = [(label, [int(n) for n in box.findall(cell)]) for label, cell in table["rows"]]
        trial = [spaces for label, spaces in rows if label.startswith("Trial")]
        assert trial and all(spaces == [1, 1 + spec.TEETH // 2] for spaces in trial)
        labels = [label for label, _spaces in rows]
        assert max(i for i, label in enumerate(labels) if label.startswith("Trial")) < labels.index("Circuit 62–73")
        assert rows[-1] == ("Circuit, no chips", [1, 61])

        space, cut = 61, {1, 61}
        no_chips = []
        for ticked in (n for label, spaces in rows[:-1] if label.startswith("Circuit") for n in spaces):
            space = space % spec.TEETH + 1
            assert ticked == space
            (no_chips.append if space in cut else cut.add)(space)
        assert cut == set(range(1, spec.TEETH + 1))
        assert no_chips == [1, 61]
        cards.append(table["rows"])
    assert cards[0] == cards[1]

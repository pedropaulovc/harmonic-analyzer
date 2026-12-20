"""The crank drive gear's plan and CAM recipe agree with its model and kit.

``cad/process/dt_crank_drive_gear/cam.py`` writes its one-space program
itself; its ``context`` runs here on the drawing's requirement manifest with
no FreeCAD and no SolidWorks, and refuses any plan number that disagrees with
the drawing. The posted program is stood in for by the recipe's own lines
under the grbl post's spindle start, so every check the recipe declares runs
on them, and seeded faults show each check catches what it guards. The plan's
set-up arithmetic (the tilted head's touch-offs, the span's answer to depth,
the index) is recomputed from the spec and the kit's own numbers.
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
from _test_probe_body import BODY_R_IN, REACH_IN
import cam_nc
import dt_cone_gear_tl_arbor_assembly_spec as kit
import dt_cone_gear_tl_keyed_arbor_spec as keyed
import dt_crank_drive_gear_spec as spec
import export_features

STEM = "dt_crank_drive_gear"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4
P = PLAN["parameters"]
TIPS = FEATURES["features"]["tips"]


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "gear.step")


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
    assert context["teeth"] == spec.TEETH == PLAN["setups"][3]["indexing"]["positions"]


def test_the_file_cuts_in_g55_selected_before_its_first_move(context) -> None:
    # Setup 4's zeros are off the vise: the file's first body line selects
    # G55 (the preamble stays in G54), and no other line changes the offset.
    lines = context["lines"]
    assert lines[0] == "G55"
    assert not {"G54", "G55", "G56", "G57", "G58", "G59"} & {w for line in lines[1:] for w in line.split()}


def test_the_program_runs_on_the_cutter_already_touched_off() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == ()
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["dt-crank-drive-gear-01-teeth"]


def test_a_climb_pass_is_caught(context, tmp_path) -> None:
    # The same passes run the other way along X: climb under M3.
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
        ("plunge_in", 0.09),
        ("x_cross_in", -0.07),
        ("x_north_in", -0.2617),
        ("x_start_in", -0.25),
        ("x_end_in", -0.01),
        ("rough_plunge_in", 0.09),
        ("y_touch_set_in", -0.006),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 200),
        ("tilt_deg", 15.0),
    ],
)
def test_context_refuses_a_plan_number_off_the_drawing(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError):
        _context(plan)


def test_the_tilted_heads_numbers_are_the_drawings() -> None:
    tilt = math.radians(spec.TOOTH_INCLINATION_DEG)
    c, s, t = math.cos(tilt), math.sin(tilt), math.tan(tilt)
    crossing = TIPS["crossing_nominal_mm"] / IN
    width = FEATURES["features"]["north_face"]["width_nominal"] / IN
    od = TIPS["nominal_dia"] / IN
    probe = P["probe_radius_mm"] / IN
    assert P["x_cross_in"] == pytest.approx(-crossing / c, abs=1e-4)
    assert P["x_north_in"] == pytest.approx(-width / c, abs=1e-4)
    # The probe's ball on the leaning chamfered face.
    # Touched x0_touch_rise_in over the cutter's height, where the leaning
    # face stands its drift, rise tan 12°, toward −X.
    assert P["x0_drift_in"] == pytest.approx(P["x0_touch_rise_in"] * t, abs=1e-4)
    assert P["x_probe_lean_in"] == pytest.approx(probe / c - probe, abs=1e-4)
    # That high, the ball stays inside the rim touching the face and clears
    # Op 170's Ø1.75 collar on its way down past it (.33 long, on the face).
    ball = P["probe_ball_r_in"]
    collar_r = max(keyed.COLLAR_DIAS) / IN / 2
    collar_len = keyed.COLLAR_LENGTH / IN
    def from_axis(past_face: float) -> float:
        return P["x0_touch_rise_in"] / c - t * (crossing + past_face)
    assert from_axis(ball) + ball < od / 2 - 0.05
    assert from_axis(collar_len + ball) - ball > collar_r + 0.05
    # The probe's Y0 on the grip's axis; the axis's rise along the check.
    assert P["grip_dia_in"] == pytest.approx(kit.arbor.GRIP_DIA / IN, abs=5e-3)
    assert P["grip_r_in"] == pytest.approx(P["grip_dia_in"] / 2, abs=1e-4)
    assert P["check_dz_in"] == pytest.approx(P["check_dx_in"] * t, abs=2e-4)
    # Accepted within the drawing's tooth-line band (tips.inclination_deg).
    lo, hi = TIPS["inclination_deg"]
    assert P["tilt_tol_deg"] == pytest.approx((hi - lo) / 2)
    assert lo <= P["tilt_deg"] <= hi
    # The DRO window lies inside the drawing's band, not at its edges.
    assert P["check_dz_min_in"] >= P["check_dx_in"] * math.tan(math.radians(lo))
    assert P["check_dz_max_in"] <= P["check_dx_in"] * math.tan(math.radians(hi))
    # Z0 through the 1-2-3 block: the rim's top line stands D / 2c over the
    # axis and rises along it at the tilt from the chamfered face's centre
    # (crossing c along X and crossing s up from the crossing); the ball
    # reads the slope r (1/c - 1) high; the leaf adds its thickness.
    x_face = P["x_cross_in"] + crossing * c
    rim_const = crossing * s + (P["x_rim_in"] - x_face) * t + probe * (1 / c - 1) + P["leaf_in"]
    assert P["z_factor"] == pytest.approx(1 / (2 * c), abs=1e-4)
    assert P["z_sub_in"] == pytest.approx(-rim_const, abs=1e-4)
    # The probe's touch on the rim's top lands inside the blank's top, between
    # the chamfered face's corner and the parted face's, the ball clear of both.
    south_corner = x_face - od / 2 * s
    assert south_corner - width * c + probe < P["x_rim_in"] < south_corner - probe
    # The X0 touch: the ball's centre at the cutter's plane, in Op 160's frame
    # (Z0 the ball's bottom on the grip's crest probe_station_in from the jaws).
    standoff = (P["standoff_min_in"] + P["standoff_max_in"]) / 2
    rise = (standoff - P["probe_station_in"] + width - crossing) * s
    # At that station the probe's body (_test_probe_body) stays off a chuck face flush with the jaws, and the ball
    # stays on the grip short of the neck.
    station = P["probe_station_in"]
    assert station / c + REACH_IN * t > BODY_R_IN + 0.05
    assert station + P["probe_ball_r_in"] < P["standoff_min_in"] - kit.arbor.NECK_LENGTH / IN - 0.05
    crest = P["grip_r_in"] / c + P["probe_ball_r_in"] * (1 / c - 1)
    assert P["x0_probe_z_in"] == pytest.approx(rise - crest - P["probe_ball_r_in"] + P["x0_touch_rise_in"], abs=2e-4)


def test_the_span_sets_the_depth() -> None:
    lo, hi = (v / IN for v in TIPS["span"])
    assert P["span_mid_in"] == pytest.approx((lo + hi) / 2, abs=1e-4)
    # A normal-plane span changes 2 sin(pressure angle) per unit of plunge.
    gain = 1 / (2 * math.sin(math.radians(20.0)))
    assert P["span_gain"] == pytest.approx(gain, abs=0.01)
    # The first run's allowance puts the span over the band, and one
    # correction by the printed rule brings it to mid-band.
    first = P["span_mid_in"] + P["first_run_shallow_in"] / gain
    assert first > hi
    assert first - (P["span_gain"] * (first - P["span_mid_in"])) / gain == pytest.approx(P["span_mid_in"], abs=2e-4)


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    setup = PLAN["setups"][3]
    assert setup["indexing"]["positions"] == spec.TEETH == 64
    # 40:1 worm: 40/64 of a turn is 10 spaces on a 16-hole circle.
    assert head["worm_ratio"] * 16 / spec.TEETH == 10
    assert 16 in head["plate_holes"]["A"]


def test_the_kit_numbers_are_the_kits() -> None:
    assert P["standoff_min_in"] == pytest.approx(kit.GRIP_SHOULDER_MIN / IN, abs=5e-3)
    assert P["standoff_max_in"] == pytest.approx(kit.GRIP_SHOULDER_MAX / IN, abs=5e-3)
    assert P["nut_torque_in_lb"] == kit.NUT_TORQUE_IN_LB


def test_the_arbors_deflection_is_the_plans() -> None:
    # A cantilever from the jaw faces, stepped: the Ø.61 grip out to the Ø.50
    # neck, the neck to the shoulder, the Ø.376 seat to the blank's middle;
    # the side load there. Deflection = F/E · ∫ (a − x)² / I(x) dx.
    arbor = kit.arbor
    width = FEATURES["features"]["north_face"]["width_nominal"] / IN
    shoulder = P["standoff_max_in"]
    a = shoulder + width / 2
    steps = [
        (0.0, shoulder - arbor.NECK_LENGTH / IN, arbor.GRIP_DIA / IN),
        (shoulder - arbor.NECK_LENGTH / IN, shoulder, arbor.STANDOFF_DIA / IN),
        (shoulder, a, arbor.SEAT_DIA / IN),
    ]
    e_psi = 29.0e6
    total = sum(((a - x0) ** 3 - (a - x1) ** 3) / 3 / (math.pi * d**4 / 64) for x0, x1, d in steps)
    deflection = P["side_load_lb"] * total / e_psi
    assert deflection <= P["arbor_deflection_in"]
    assert P["arbor_deflection_in"] == pytest.approx(round(deflection, 4), abs=1e-4)
    tips = FEATURES["features"]["tips"]["nominal_dia"] / IN
    assert P["rim_past_collar_in"] == pytest.approx((tips - P["collar_dia_in"]) / 2, abs=5e-3)


def test_the_blank_leaves_the_facing_allowances() -> None:
    width = FEATURES["features"]["north_face"]["width_nominal"] / IN
    assert P["width_aim_in"] == pytest.approx(width, abs=1e-4)
    # Parted .038 over the width; the groove clear of the turned length and
    # the drill and reamer through past it.
    assert P["part_z_in"] > width + 0.02
    kerf_end = P["part_z_in"] + P["blade_width_in"]
    assert kerf_end < P["turn_to_z_in"] < P["drill_depth_in"] < P["s1_out_in"]
    # The reamer, zeroed with its 45° lead seated in the 90° countersunk mouth
    # (its full diameter at the mouth's leg inside Z0, its nose .03 further),
    # runs its full diameter past the kerf and stops its nose short of the
    # drill's full diameter (the lips zeroed on the Ø.25 spot's rim, the
    # corners .033 further out), even after Op 50's one .030 recovery.
    mouth = (P["csk_mouth_max_in"] - FEATURES["features"]["bore"]["dia"][0] / IN) / 2
    full = P["ream_depth_in"] + mouth
    assert kerf_end + 0.02 < full
    assert full + 0.03 + 0.03 < P["drill_depth_in"] - 0.033
    # The countersink's mouth is the drawing's chamfer on the bore.
    bore = FEATURES["features"]["bore"]
    lo, hi = (v / IN for v in bore["chamfer"])
    dia = bore["dia"][0] / IN
    assert P["csk_mouth_min_in"] == pytest.approx(dia + 2 * lo, abs=1e-3)
    assert P["csk_mouth_max_in"] == pytest.approx(dia + 2 * hi, abs=1e-3)
    assert P["csk_mouth_min_in"] < P["csk_mouth_aim_in"] < P["csk_mouth_max_in"]

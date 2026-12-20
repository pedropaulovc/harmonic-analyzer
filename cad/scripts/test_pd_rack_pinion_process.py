"""The reducer disc's plan and CAM recipe agree with its model and arbor.

``cad/process/pd_rack_pinion/cam.py`` writes its one-space program itself;
its ``context`` runs here on the drawing's requirement manifest with no
FreeCAD and no SolidWorks, and refuses any plan number that disagrees with
the drawing. The posted program is stood in for by the recipe's own lines
under the grbl post's spindle start, so every check the recipe declares runs
on them, and seeded faults show each check catches what it guards. The plan's
set-up arithmetic (the cutting arbor's clearances, the span's answer to
depth, the index, the blank's allowances) is recomputed from the spec and the
arbor's fixture record.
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
import _shop_equipment
import cam_nc
import export_features
import pd_rack_pinion_spec as spec

STEM = "pd_rack_pinion"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
ARBOR = _shop_equipment.load()["fixtures"]["pd-rack-pinion-cutting-arbor"]
IN = 25.4
P = PLAN["parameters"]
TIPS = FEATURES["features"]["tips"]
WIDTH = FEATURES["features"]["rear_face"]["width_nominal"] / IN
TEETH_SETUP = 2


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "disc.step")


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


def test_the_plan_is_an_enrolled_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS


def test_the_posted_space_passes_its_checks(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    assert context["teeth"] == spec.TEETH == PLAN["setups"][TEETH_SETUP]["indexing"]["positions"]


def test_the_file_cuts_in_g55_selected_before_its_first_move(context) -> None:
    # Setup 3's zeros are off the vise: the file's first body line selects
    # G55 (the preamble stays in G54), and no other line changes the offset.
    lines = context["lines"]
    assert lines[0] == "G55"
    assert not {"G54", "G55", "G56", "G57", "G58", "G59"} & {w for line in lines[1:] for w in line.split()}


def test_the_program_runs_on_the_cutter_already_touched_off() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == ()
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["pd-rack-pinion-01-teeth"]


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
        ("plunge_in", 0.05),
        ("x_front_in", -0.125),
        ("od_nominal_in", 3.1615),
        ("x_start_in", -0.1),
        ("x_start_in", -0.4),
        ("x_end_in", -0.01),
        ("rough_plunge_in", 0.05),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 200),
        ("cutter_feed_in_min", 3.0),
        ("disc_dia_in", 3.08),
    ],
)
def test_context_refuses_a_plan_number_off_the_drawing(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError):
        _context(plan)


def test_the_file_cuts_to_the_middle_of_the_drawings_depth() -> None:
    # Y0 is the tooth tip on the drawing's (largest) outside, so the root
    # stands the file's plunge inside it whatever the turned D is: the middle
    # of the drawing's depth of cut, and the deepest root on the spec's least.
    od = TIPS["nominal_dia"] / IN
    assert P["od_nominal_in"] == pytest.approx(od, abs=1e-4)
    lo, hi = (v / IN for v in TIPS["plunge"])
    assert P["plunge_in"] == pytest.approx((lo + hi) / 2, abs=1e-4)
    assert od / 2 - hi >= spec.ROOT_DIA_MIN / IN / 2 - 1e-4
    assert P["rough_plunge_in"] == pytest.approx(P["plunge_in"] - 0.02, abs=1e-4)
    assert P["plunge_mm"] == pytest.approx(P["plunge_in"] * IN, abs=1e-3)
    assert P["rough_plunge_mm"] == pytest.approx(P["rough_plunge_in"] * IN, abs=1e-3)


def test_the_arbor_clears_the_cutter_and_backs_the_web() -> None:
    assert P["standoff_min_in"] < ARBOR["body_standoff_in"] < P["standoff_max_in"]
    assert P["body_dia_in"] == ARBOR["body_dia_in"]
    assert P["disc_dia_in"] == ARBOR["backing_disc_dia_in"]
    assert P["disc_thickness_in"] == ARBOR["backing_disc_thickness_in"]
    assert ARBOR["journal_dia_in"] == pytest.approx(spec.BORE_DIA / IN, abs=1e-4)
    # The stack is longer than the journal: the washer clamps the outer disc.
    stack = 2 * ARBOR["backing_disc_thickness_in"] + WIDTH
    assert stack > ARBOR["journal_length_in"]
    assert ARBOR["overall_length_in"] == pytest.approx(
        ARBOR["body_grip_in"] + ARBOR["body_standoff_in"] + ARBOR["journal_length_in"] + ARBOR["thread_length_in"], abs=0.11
    )
    # The cutter's far edge at the Y entry against the jaw faces.
    jaws = -(WIDTH + P["disc_thickness_in"] + P["standoff_min_in"])
    assert P["x_start_in"] - P["cutter_dia_in"] / 2 > jaws + 0.15
    # The least root radius stands outside the discs.
    least_root = spec.ROOT_DIA_MIN / IN / 2
    assert least_root - P["disc_dia_in"] / 2 == pytest.approx(0.036, abs=2e-3)
    # The rapids along X clear the blank's outside.
    assert -P["y_index_in"] >= 0.2


def test_the_reamer_ends_inside_the_drills_full_diameter() -> None:
    # Op 100 zeros the 15/32 drill's quill with its lips on the Ø.25 spot's
    # rim; Op 110 zeros the .4800 reamer with its lead in the drilled mouth.
    # The reamer's end (its lead past its full diameter, at most .08 D) must
    # stay short of the drill's full diameter, or it bottoms on the cone.
    drill_r, spot_r, reamer = 15 / 32 / 2, 0.25 / 2, spec.BORE_DIA / IN
    drill_full = P["drill_quill_in"] - (drill_r - spot_r) / math.tan(math.radians(59))
    reamer_full = P["ream_quill_in"] - (reamer / 2 - drill_r)
    assert drill_full - (reamer_full + 0.08 * reamer) >= 0.03
    assert P["drill_depth_mm"] == pytest.approx(P["drill_quill_in"] * IN, abs=1e-3)


def test_the_arbors_deflection_is_the_plans() -> None:
    # Pinned at the jaw faces and the tailstock centre (the arbor's end), on
    # the Ø.480 journal; the side load at the blank's middle.
    span = P["arbor_span_mm"] / IN
    assert span == pytest.approx(ARBOR["body_standoff_in"] + ARBOR["journal_length_in"] + ARBOR["thread_length_in"], abs=0.01)
    a = P["blank_station_mm"] / IN
    assert a == pytest.approx(ARBOR["body_standoff_in"] + ARBOR["backing_disc_thickness_in"] + WIDTH / 2, abs=0.01)
    b = span - a
    inertia = math.pi * (P["journal_dia_mm"] / IN) ** 4 / 64
    deflection = P["side_load_lb"] * a**2 * b**2 / (3 * 29.0e6 * inertia * span)
    assert deflection <= P["arbor_deflection_in"]


def test_the_calipers_reference_band_brackets_the_drawings_span() -> None:
    # The drawing's span (REF) covers its whole depth band: the calipers'
    # reference band brackets it.
    lo, hi = (v / IN for v in TIPS["span_ref"])
    assert TIPS["span_teeth"] == spec.SPAN_TEETH == 17
    assert P["span_check_min_in"] < lo < hi < P["span_check_max_in"]
    assert P["span_check_min_mm"] == pytest.approx(P["span_check_min_in"] * IN, abs=1e-4)
    assert P["span_check_max_mm"] == pytest.approx(P["span_check_max_in"] * IN, abs=1e-4)


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    setup = PLAN["setups"][TEETH_SETUP]
    assert setup["indexing"]["positions"] == spec.TEETH == 150
    # 40:1 worm: 40/150 of a turn is 4 spaces on a 15-hole circle.
    assert head["worm_ratio"] * 15 / spec.TEETH == 4
    assert 15 in head["plate_holes"]["A"]


def test_the_blank_leaves_the_allowances() -> None:
    assert P["blank_axial_in"] >= P["thickness_gate_in"] >= WIDTH + 0.002 - 1e-9
    # The corners off leave a circle over the outside and a swing in the 4-jaw.
    half, back = P["blank_side_in"] / 2, P["corner_back_in"]
    vertex = math.hypot(half, half - back)
    assert P["blank_swing_mm"] == pytest.approx(2 * vertex * IN, abs=0.05)
    assert (2 * half - back) / math.sqrt(2) > P["od_nominal_in"] / 2 + 0.05
    lo, hi = (v / IN for v in TIPS["dia"])
    assert lo < P["od_aim_in"] < hi
    rear_max = FEATURES["features"]["rear_face"]["width"][1] / IN
    nose_r = 0.4 / IN  # TCGT110204-HAL R0.4 mm (.0157 in) corner radius
    assert P["od_cut_z_in"] >= rear_max + nose_r
    assert P["od_cut_z_in"] < rear_max + nose_r + 0.02
    for cut in PLAN["setups"][1]["operations"][4]["turning_cuts"]:
        assert cut["end_z_mm"] == pytest.approx(-P["od_cut_z_in"] * IN, abs=1e-4)
    # The bore's chamfer is read directly as a 45° leg with the 10x loupe's
    # 0.1 mm (.0039 in) reticle divisions (#4384; calipers' inside jaws sit at
    # an unknown depth on the cone).
    bore = FEATURES["features"]["bore"]
    clo_mm, chi_mm = bore["chamfer"]
    reticle_mm = 0.1
    assert 1.25 <= clo_mm / reticle_mm <= 1.35
    assert 3.75 <= chi_mm / reticle_mm <= 3.85
    op_chamfer = PLAN["setups"][3]["operations"][1]
    assert "loupe" in PLAN["setups"][3].get("uses", [])
    assert "1¼–3¾ divisions" in op_chamfer["inspection"]
    assert "calipers" not in op_chamfer["instruction"].lower()

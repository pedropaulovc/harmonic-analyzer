"""The feed pinion sleeve's plan and CAM recipe agree with its model.

``cad/process/pd_transgear_feed_pinion/cam.py`` writes its two programs
itself: the D-flat and one tooth space. Its ``context`` runs here on the
drawing's requirement manifest with no FreeCAD and no SolidWorks, and refuses
any plan number that disagrees with the drawing. The posted programs are
stood in for by the recipe's own lines under the grbl post's tool change and
spindle start, so every check the recipe declares runs on them, and seeded
faults show each check catches what it guards. The plan's set-up arithmetic
(the cutter's clearances, the flat's wall, the span's answer to depth, the
index, the piece's allowances, the piece's deflection) is recomputed from the
spec.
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
import pd_transgear_feed_pinion_spec as spec

STEM = "pd_transgear_feed_pinion"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4
P = PLAN["parameters"]
F = FEATURES["features"]
TIPS = F["tips"]
LENGTH = F["nose_face"]["station_nominal"] / IN
MILL_SETUP = 1
FLAT, TEETH = (name for name, _keys in RECIPE.PROGRAMS)


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "sleeve.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path, teeth: list[str] | None = None, flat: list[str] | None = None, spindle: str = "M3") -> None:
    """The programs as the runtime posts them: the grbl preamble; for the flat
    the M5/M6 tool change before any move, for the teeth no M6 (the cutter is
    on its arbor, touched off); the spindle start; the lines with the feeds
    in in/min; the postamble."""
    for name, tool, lines, change in (
        (FLAT, ctx["endmill"], flat or ctx["flat_lines"], True),
        (TEETH, ctx["tool"], teeth or ctx["teeth_lines"], False),
    ):
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        if change:
            text += ["M5", f"(TOOL CHANGE: T{tool['number']} {tool['name']})", f"M6 T{tool['number']}"]
        text += [f"{spindle} S{tool['rpm']:g}"]
        text += [line.format(feed=f"{tool['feed']:.3f}", plunge=f"{tool['plunge']:.3f}") for line in lines]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, text)) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_the_plan_is_an_enrolled_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS


def test_the_posted_programs_pass_their_checks(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    assert context["teeth"] == spec.TEETH == PLAN["setups"][MILL_SETUP]["indexing"]["positions"]


def test_only_the_flat_loads_its_tool() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == (FLAT,)
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["pd-transgear-feed-pinion-01-flat", "pd-transgear-feed-pinion-02-teeth"]


def test_a_climb_pass_is_caught(context, tmp_path) -> None:
    x0, x1 = (f"X{P[k] * IN:.4f}" for k in ("x_start_in", "x_end_in"))
    swapped = [line.replace(x0, "@").replace(x1, x0).replace("@", x1) for line in context["teeth_lines"]]
    _post(context, tmp_path, teeth=swapped)
    assert any(f.check in ("passes", "cut") for f in _findings(context, tmp_path))


def test_a_reversed_spindle_is_caught(context, tmp_path) -> None:
    _post(context, tmp_path, spindle="M4")
    assert any(f.check == "cut" for f in _findings(context, tmp_path))


def test_a_deeper_finish_pass_is_caught(context, tmp_path) -> None:
    deep = f"Y{(P['plunge_in'] + 0.002) * IN:.4f}"
    lines = [line.replace(f"Y{P['plunge_in'] * IN:.4f}", deep) for line in context["teeth_lines"]]
    _post(context, tmp_path, teeth=lines)
    assert any(f.check == "passes" for f in _findings(context, tmp_path))


def test_a_deeper_flat_is_caught(context, tmp_path) -> None:
    deep = f"Z{(P['flat_z_in'] - 0.003) * IN:.4f}"
    lines = [line.replace(f"Z{P['flat_z_in'] * IN:.4f}", deep) for line in context["flat_lines"]]
    _post(context, tmp_path, flat=lines)
    assert any(f.check == "depth" for f in _findings(context, tmp_path))


def test_a_low_rapid_over_the_tips_is_caught(context, tmp_path) -> None:
    low = f"Z{0.20 * IN:.4f}"
    lines = [line.replace(f"Z{P['flat_clear_z_in'] * IN:.4f}", low) for line in context["flat_lines"]]
    _post(context, tmp_path, flat=lines)
    assert any(f.check == "rapid" for f in _findings(context, tmp_path))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("plunge_in", 0.072),
        ("x_rear_in", -0.9),
        ("od_nominal_in", 0.45),
        ("flat_z_in", 0.14),
        ("x_start_in", -0.9),
        ("x_end_in", -0.5),
        ("x_end_in", -0.3),
        ("rough_plunge_in", 0.08),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 200),
        ("cutter_feed_in_min", 3.0),
        ("flat_x1_in", -0.13),
        ("flat_x1_in", -0.25),
        ("flat_x2_in", -0.14),
        ("flat_y_in", 0.25),
        ("flat_clear_z_in", 0.2),
        ("em_rpm", 3000),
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
    # of the drawing's depth of cut, the deepest root on the drawing's least.
    od = TIPS["nominal_dia"] / IN
    assert P["od_nominal_in"] == pytest.approx(od, abs=1e-4)
    lo, hi = (v / IN for v in TIPS["plunge"])
    assert P["plunge_in"] == pytest.approx((lo + hi) / 2, abs=1e-4)
    assert od / 2 - hi >= TIPS["root_dia_min_mm"] / IN / 2 - 1e-4
    assert P["rough_plunge_in"] == pytest.approx(P["plunge_in"] - 0.02, abs=1e-4)
    assert P["plunge_mm"] == pytest.approx(P["plunge_in"] * IN, abs=1e-3)
    assert P["rough_plunge_mm"] == pytest.approx(P["rough_plunge_in"] * IN, abs=1e-3)
    # The tips are turned past the cutter's chord at its entry: the cutter's
    # reach along X at full depth, sqrt(2 R plunge), behind its centre.
    reach = math.sqrt(2 * P["cutter_dia_in"] / 2 * P["plunge_in"])
    assert P["x_start_in"] - reach > -P["tips_to_z_in"]


def test_the_cutter_clears_the_jaws_and_the_centre() -> None:
    # At the entry the cutter's far edge against the head's jaw faces.
    assert P["x_start_in"] - P["cutter_dia_in"] / 2 > -P["stick_out_in"] + 0.15
    # At the cut's end its near edge stays short of the tailstock centre's
    # block, which stands .75 or more past the nose.
    assert P["x_end_in"] + P["cutter_dia_in"] / 2 < 0.75
    # The rapids along X clear the tips.
    assert -P["y_index_in"] >= 0.2
    # Full depth and run-out against the drawing.
    assert P["x_end_in"] - P["x_rear_in"] >= TIPS["full_depth_min"] / IN
    assert P["x_end_in"] - P["x_rear_in"] + 0.057 <= TIPS["cutter_runout_max"] / IN


def test_the_flats_wall_and_checks_are_the_drawings() -> None:
    wall = P["flat_x1_in"] - P["em_dia_in"] / 2 + LENGTH
    lo, hi = (v / IN for v in F["flat"]["end_station"])
    assert lo <= wall <= hi
    assert P["wall_from_nose_min_in"] == pytest.approx(LENGTH + 0.001 - hi, abs=1e-3)
    assert P["wall_from_nose_max_in"] == pytest.approx(LENGTH - 0.001 - lo, abs=1e-3)
    to_axis = [v / IN for v in F["flat"]["to_axis"]]
    boss_half = (spec.BOSS_DIA + spec.BOSS_DIA_BAND[0] / 2) / IN / 2
    assert P["flat_mic_min_in"] == pytest.approx(to_axis[0] + boss_half, abs=1e-4)
    assert P["flat_mic_max_in"] == pytest.approx(to_axis[1] + boss_half, abs=1e-4)
    for key in ("flat_mic_min", "flat_mic_max", "wall_from_nose_min", "wall_from_nose_max", "span_check_min", "span_check_max"):
        assert P[f"{key}_mm"] == pytest.approx(P[f"{key}_in"] * IN, abs=1e-3)
    # The drawing's wall from the flat to the bore at the limits.
    assert to_axis[0] - F["bore"]["dia"][1] / IN / 2 >= 0.072 - 1e-4


def test_the_calipers_sanity_band_brackets_the_span_over_the_depth_band() -> None:
    # The span (REF) is the spec's at the REF plunge's ±.0004 setting window;
    # it moves 2 sin(πN/z) per unit of depth across the drawing's depth band.
    lo, hi = (v / IN for v in TIPS["span_ref"])
    assert TIPS["span_teeth"] == spec.SPAN_TEETH == 2
    sensitivity = 2 * math.sin(math.pi * spec.SPAN_TEETH / spec.TEETH)
    ref = TIPS["plunge_ref_mm"] / IN
    shallow, deep = (v / IN for v in TIPS["plunge"])
    assert P["span_check_min_in"] < lo - sensitivity * max(0.0, deep - (ref + 0.0004))
    assert P["span_check_max_in"] > hi + sensitivity * max(0.0, (ref - 0.0004) - shallow)


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    assert PLAN["setups"][MILL_SETUP]["indexing"]["positions"] == spec.TEETH == 12
    assert head["direct_index_positions"] % spec.TEETH == 0


def test_the_pieces_deflection_is_the_plans() -> None:
    # Pinned at the jaw faces and the tailstock centre, on the root less
    # the bore; the side load at the teeth's middle.
    span = P["piece_span_mm"] / IN
    assert span == pytest.approx(P["stick_out_in"], abs=1e-3)
    a = P["teeth_station_mm"] / IN
    assert a == pytest.approx(P["stick_out_in"] + (P["x_rear_in"] + P["x_end_in"]) / 2 + 0.05, abs=0.06)
    b = span - a
    root = TIPS["root_dia_min_mm"] / IN
    bore = F["bore"]["dia"][1] / IN
    inertia = math.pi * (root**4 - bore**4) / 64
    deflection = P["side_load_lb"] * a**2 * b**2 / (3 * 29.0e6 * inertia * span)
    assert deflection <= P["piece_deflection_in"]


def test_the_piece_leaves_the_allowances() -> None:
    assert P["blank_z_in"] >= P["s1_out_in"] + 1.5
    assert P["s1_out_in"] >= P["tips_to_z_in"] + 0.1
    assert P["part_z_in"] == pytest.approx(LENGTH + 0.02, abs=1e-4)
    assert P["x_part_in"] == pytest.approx(-P["part_z_in"], abs=1e-6)
    assert P["step_z_in"] == pytest.approx(LENGTH - F["step_face"]["station_nominal"] / IN, abs=1e-3)
    # The reamer and the drill pass the part-off's kerf.
    assert P["ream_depth_in"] > P["part_z_in"] + P["blade_width_in"]
    # The neck stands on the bore with wall.
    assert P["neck_dia_in"] / 2 - F["bore"]["dia"][1] / IN / 2 >= 0.03

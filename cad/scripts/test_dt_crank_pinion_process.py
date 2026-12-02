"""The crank pinion's plan and CAM recipe agree with its model.

``cad/process/dt_crank_pinion/cam.py`` writes its one-space program itself;
its ``context`` runs here on the drawing's requirement manifest with no
FreeCAD and no SolidWorks, and refuses any plan number that disagrees with
the drawing. The posted program is stood in for by the recipe's own lines
under the grbl post's spindle start, so every check the recipe declares runs
on them, and seeded faults show each check catches what it guards. The
plan's set-up arithmetic (the touch-offs, the index, the lengths) is
recomputed from the drawing and the shop.
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _process_plans
import _shop_equipment
import cam_nc
import dt_crank_pinion_spec as spec
import export_features

STEM = "dt_crank_pinion"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4
P = PLAN["parameters"]
F = FEATURES["features"]
TIPS = F["tips"]
TEETH_SETUP = next(s for s in PLAN["setups"] if isinstance(s.get("indexing"), dict))


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "pinion.step")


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
    (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, text)) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_the_posted_space_passes_its_checks(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    assert context["teeth"] == spec.TEETH == TEETH_SETUP["indexing"]["positions"]


def test_the_program_runs_on_the_cutter_already_touched_off() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == ()
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["dt-crank-pinion-01-teeth"]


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
        ("plunge_in", 0.095),
        ("boss_from_z_in", 0.40),
        ("od_nominal_in", 0.75),
        ("x_start_in", -0.40),
        ("x_end_in", -0.01),
        ("rough_plunge_in", 0.095),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 200),
    ],
)
def test_context_refuses_a_plan_number_off_the_drawing(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError):
        _context(plan)


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    # 40:1 worm: 40/16 is two turns and 8 spaces on a 16-hole circle.
    turns, holes = divmod(head["worm_ratio"] * 16 // spec.TEETH, 16)
    assert (turns, holes) == (2, 8)
    assert 16 in head["plate_holes"]["A"]


def test_the_lengths_are_the_drawings() -> None:
    teeth = TIPS["face_width_nominal"] / IN
    shoulder_lo, shoulder_hi = (v / IN for v in TIPS["shoulder_length"])
    length_lo, length_hi = (v / IN for v in F["boss_end"]["length"])
    assert P["boss_from_z_in"] == pytest.approx(teeth, abs=5e-3)
    assert shoulder_lo <= P["band_from_z_in"] <= shoulder_hi
    assert length_lo <= P["length_aim_in"] <= length_hi
    # Parted long for the facing; the drill and reamer past the part-off;
    # the neck clear past the kerf.
    kerf_end = P["part_z_in"] + P["blade_width_in"]
    assert P["part_z_in"] > P["length_aim_in"]
    assert kerf_end < P["ream_depth_in"] < P["drill_depth_in"]
    assert kerf_end < P["neck_to_z_in"] < P["s2_out_in"]
    # The tips, band and boss aims inside the drawing's bands.
    for key, feature in (("od_aim_in", "tips"), ("band_dia_aim_in", "turned_band"), ("boss_dia_aim_in", "boss")):
        lo, hi = (v / IN for v in F[feature]["dia"])
        assert lo <= P[key] <= hi


def test_the_reamer_is_set_to_the_bore() -> None:
    lo, hi = (v / IN for v in F["bore"]["dia"])
    assert lo - 1e-9 <= P["ream_final_in"] <= hi + 1e-9
    assert P["ream_first_in"] < lo


def test_the_span_check_holds_the_drawings_ref() -> None:
    lo, hi = (v / IN for v in TIPS["span_ref"])
    assert P["span_check_min_in"] < lo < hi < P["span_check_max_in"]


def test_the_probe_numbers_are_the_probes() -> None:
    probe = _shop_equipment.load()["cnc"]["touch-probe"]
    radius = P["probe_radius_mm"] / IN
    assert radius == pytest.approx(probe["effective_tip_dia_mm"] / 2 / IN, abs=1e-4)
    assert P["x_probe_set_in"] == pytest.approx(radius, abs=1e-4)
    assert P["neck_r_in"] == pytest.approx(P["boss_dia_aim_in"] / 2, abs=1e-4)
    assert P["probe_y_set_in"] == pytest.approx(-(P["neck_r_in"] + radius), abs=1e-4)

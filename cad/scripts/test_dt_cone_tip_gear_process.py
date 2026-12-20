"""The cone tip gear's plan and CAM recipe agree with its model and kit.

``cad/process/dt_cone_tip_gear/cam.py`` writes its one-space program itself;
its ``context`` runs here on the drawing's requirement manifest with no
FreeCAD and no SolidWorks, and refuses any plan number that disagrees with
the drawing. The posted program is stood in for by the recipe's own lines
under the grbl post's spindle start, so every check the recipe declares runs
on them, and seeded faults show each check catches what it guards. The
plan's set-up arithmetic (the stations, the cutter's reach, the over-pins
size's answer to depth, the index, the beam the deflection screen bends) is
recomputed from the spec and the cutter kit's own numbers.
"""

from __future__ import annotations

import copy
import math
import tomllib
from pathlib import Path

import numpy as np
import pytest

import _cam_programs
import _gcode
import _live_centre_tools as centre_tools
import _process_plans
from _test_probe_body import BODY_R_IN
import cam_nc
import dt_cone_tip_gear_spec as spec
import dt_cone_tip_gear_tl_cutter_spec as kit
import export_features

STEM = "dt_cone_tip_gear"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4
P = PLAN["parameters"]
F = FEATURES["features"]
TIPS = F["tips"]
MILL = next(s for s in PLAN["setups"] if s.get("machine_ref") == "pm-30mv")


def _band_in(band: list[float]) -> tuple[float, float]:
    return band[0] / IN, band[1] / IN


def _mid(band: list[float]) -> float:
    lo, hi = _band_in(band)
    return (lo + hi) / 2


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "gear.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path, lines: list[str] | None = None, spindle: str = "M3") -> None:
    """The program as the runtime posts it: the grbl preamble, the spindle
    start (no M6: the fly cutter is in its collet, touched off), the lines
    with the feeds in in/min, the postamble."""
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
    assert context["teeth"] == spec.TEETH == MILL["indexing"]["positions"]


def test_the_file_cuts_in_g55_selected_before_its_first_move(context) -> None:
    # Setup 3's zeros are off the vise: the file's first body line selects
    # G55 (the preamble stays in G54), and no other line changes the offset.
    lines = context["lines"]
    assert lines[0] == "G55"
    assert not {"G54", "G55", "G56", "G57", "G58", "G59"} & {w for line in lines[1:] for w in line.split()}


def test_the_program_runs_on_the_cutter_already_touched_off() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == ()
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["dt-cone-tip-gear-01-leaves"]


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
        ("plunge_in", 0.045),
        ("z_south_in", 0.85),
        ("z_north_in", 0.56),
        ("leaves_aim_in", 0.171),
        ("x_start_in", -0.40),
        ("x_end_in", -0.01),
        ("x_end_in", 0.11),
        ("stem_aim_in", 0.07),
        ("rough_plunge_in", 0.045),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 200),
        ("cutter_feed_in_min", 1.0),
    ],
)
def test_context_refuses_a_plan_number_off_the_drawing(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError):
        _context(plan)


def test_the_stations_are_the_drawings() -> None:
    width = F["leaves_north"]["width_nominal"] / IN
    pivot = F["leaves_north"]["pivot_length_nominal"] / IN
    spigot = (F["leaves_south"]["plane"]["value"] - F["spigot_end"]["plane"]["value"]) / IN
    assert P["z_north_in"] - P["z_pivot_end_in"] == pytest.approx(pivot, abs=1e-4)
    assert P["z_south_in"] - P["z_north_in"] == pytest.approx(width, abs=1e-4)
    assert P["z_spigot_end_in"] - P["z_south_in"] == pytest.approx(spigot, abs=1e-4)
    # The bar past the spigot's end holds the blade's kerf (Setup 4); the
    # tail stub carries the centre hole's Ø.07 with a rim; the piece holds
    # the faced end, the setup's out-of-jaw length and a grip.
    assert P["s2_out_in"] - P["z_spigot_end_in"] >= 2 * P["blade_width_in"]
    assert P["tail_stub_dia_in"] - 0.07 >= 2 * 0.02 - 1e-9
    assert P["tail_stub_dia_mm"] == pytest.approx(P["tail_stub_dia_in"] * IN, abs=1e-3)
    assert P["s2_out_in"] > P["z_spigot_end_in"]
    assert P["piece_in"] >= P["s2_out_in"] + P["face_allowance_in"] + 0.75
    assert P["s2_out_in"] / (P["bar_dia_mm"] / IN) <= SHOP["limits"]["stickout_ld_max"]
    assert P["s2_out_mm"] == pytest.approx(P["s2_out_in"] * IN, abs=0.01)
    # The aims inside the drawing's bands.
    assert spec.SPIGOT_DIA_BAND == spec.PIVOT_DIA_BAND
    lo, hi = _band_in(F["spigot"]["dia"])
    assert lo < P["stem_aim_in"] < hi and P["stem_aim_mm"] == pytest.approx(P["stem_aim_in"] * IN, abs=1e-3)
    lo, hi = _band_in(TIPS["dia"])
    assert lo < P["leaves_aim_in"] < hi and P["leaves_aim_mm"] == pytest.approx(P["leaves_aim_in"] * IN, abs=1e-3)


def test_the_plunge_reaches_the_floor() -> None:
    floor = _mid(TIPS["root_dia"])
    assert P["plunge_in"] == pytest.approx((P["leaves_aim_in"] - floor) / 2, abs=1e-4)
    assert P["plunge_in"] - P["rough_plunge_in"] == pytest.approx(P["finish_step_mm"] / IN, abs=1e-4)
    assert P["rough_plunge_mm"] == pytest.approx(P["rough_plunge_in"] * IN, abs=1e-3)


def test_the_cutters_reach_is_the_kits() -> None:
    swing = P["swing_in"]
    assert swing == pytest.approx(kit.SWING_RADIUS / IN, abs=1e-4)
    assert swing * 2 * IN == pytest.approx(P["cutter_dia_mm"], abs=1e-3)
    tip_r = P["leaves_aim_in"] / 2 - P["plunge_in"]
    # At the plunge, the tip over the spigot.
    assert tip_r - P["stem_aim_in"] / 2 >= 0.01
    # The edge meets a surface of the leaves' radius this far from the
    # cutter's centre along X: clear of the south face at the start, short of
    # the tail stub at the end.
    reach = RECIPE.reach(swing, tip_r, P["leaves_aim_in"] / 2)
    width = F["leaves_north"]["width_nominal"] / IN
    pivot = F["leaves_north"]["pivot_length_nominal"] / IN
    assert P["x_start_in"] + reach < -width - 0.01
    assert P["x_end_in"] + reach < pivot - 0.03
    assert P["x_end_in"] > 0.0


def test_the_over_pins_size_sets_the_depth() -> None:
    lo, hi = _band_in(TIPS["over_pins"])
    assert P["pins_mid_in"] == pytest.approx((lo + hi) / 2, abs=1e-5)
    # Two pins in opposite spaces: deepening every space by d brings both in
    # by d, the size over them by 2d.
    assert P["pins_gain"] == 0.5
    first = P["pins_mid_in"] + 2 * P["first_run_shallow_in"]
    assert first > hi
    assert first - 2 * (P["pins_gain"] * (first - P["pins_mid_in"])) == pytest.approx(P["pins_mid_in"], abs=1e-6)
    assert TIPS["pin_dia_mm"] / IN == pytest.approx(0.047, abs=1e-4)


def test_x0_is_touched_on_the_leaves_edge() -> None:
    probe = P["probe_radius_mm"] / IN
    ball = SHOP["tools"]["touch-probe-3d"]["diameter_mm"] / 2 / IN  # the ball's true radius
    # A leaves' face is too narrow a ring for the ball to touch flat; its
    # outer edge takes the touch instead.
    face_ring = (P["leaves_aim_in"] - P["stem_aim_in"]) / 2
    assert face_ring < ball
    # G0 Z to probe_over_axis_in puts the ball's bottom there (Z was touched
    # off with the ball on the crest): over the pivot and the tail stub,
    # under the leaves' crest, so the ball meets their edge.
    assert P["stem_aim_in"] / 2 < P["probe_over_axis_in"]
    assert P["tail_stub_dia_in"] / 2 < P["probe_over_axis_in"] < P["leaves_aim_in"] / 2
    drop = P["probe_over_axis_in"] + ball - P["leaves_aim_in"] / 2
    assert P["probe_edge_drop_in"] == pytest.approx(drop, abs=1e-4)
    assert 0 < drop < probe
    assert P["x_probe_set_in"] == pytest.approx(math.sqrt(probe**2 - drop**2), abs=1e-4)
    assert P["x_probe_set_in"] == pytest.approx(probe - P["probe_edge_lead_in"], abs=1e-4)
    # The probe's body (_test_probe_body) stays off the
    # 3-jaw's face (its body taken as flush with the jaw faces) at the touch.
    jaw_faces_x = P["z_north_in"] - P["head_out_in"]
    assert P["x_probe_set_in"] - jaw_faces_x >= BODY_R_IN


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    assert MILL["indexing"]["positions"] == spec.TEETH == 6
    assert head["direct_index_positions"] % spec.TEETH == 0
    assert head["direct_index_positions"] // spec.TEETH == 4
    # Spaces 1 and 4 are opposite: 12 notches.
    assert 3 * head["direct_index_positions"] // spec.TEETH == 12


def test_the_cutter_setting_is_the_shops() -> None:
    setting = SHOP["settings"]["fly-cutter-dt6-c675"]
    assert setting["rpm"] == P["cutter_rpm"]
    sfm = setting["rpm"] * math.pi * 2 * P["swing_in"] / 12
    assert 30 <= sfm <= 80
    assert float(setting["feed"].split()[0]) / setting["rpm"] >= 0.001
    assert P["cutter_feed_mm_min"] == pytest.approx(P["cutter_feed_in_min"] * IN, abs=1e-3)


def test_the_beams_section_bends_as_the_stepped_piece() -> None:
    # Clamped at the jaw faces, pinned on the centre at the tail end; the
    # steps from the jaws: the bar out of the jaws to its face, the spigot,
    # the leaves (at their floor), the pivot, the tail stub. The side load at
    # the leaves' middle; the unit-load method on the propped cantilever.
    bar = P["bar_dia_mm"] / IN
    segs = [
        (P["head_out_in"] - P["z_spigot_end_in"], bar),
        (P["z_spigot_end_in"] - P["z_south_in"], P["stem_aim_in"]),
        (P["z_south_in"] - P["z_north_in"], _mid(TIPS["root_dia"])),
        (P["z_north_in"] - P["z_pivot_end_in"], P["stem_aim_in"]),
        (P["z_pivot_end_in"], P["tail_stub_dia_in"]),
    ]
    edges = np.cumsum([0.0] + [s[0] for s in segs])
    span = edges[-1]
    assert span * IN == pytest.approx(P["span_mm"], abs=0.01)
    a = span - (P["z_south_in"] + P["z_north_in"]) / 2
    assert a * IN == pytest.approx(P["leaves_station_mm"], abs=0.01)
    x = np.linspace(0.0, span, 40001)
    inertia = np.pi * np.array([segs[min(np.searchsorted(edges, v, side="right") - 1, len(segs) - 1)][1] for v in x]) ** 4 / 64

    def work(m1: np.ndarray, m2: np.ndarray) -> float:
        return float(np.trapezoid(m1 * m2 / inertia, x))

    cant = np.where(x < a, -(a - x), 0.0)
    prop = span - x
    m = cant - work(cant, prop) / work(prop, prop) * prop
    stepped = work(m, m)  # deflection × E at a, per unit load
    # A uniform pinned beam: δ·E = a² b² / (3 I L).
    d = P["beam_equiv_dia_mm"] / IN
    uniform = a**2 * (span - a) ** 2 / (3 * (math.pi * d**4 / 64) * span)
    assert uniform == pytest.approx(stepped, rel=0.02)
    assert MILL["beam"]["section_mm"]["diameter"] == "{{process.beam_equiv_dia_mm}}"


def test_no_lathe_cut_turns_the_gear_by_a_stem() -> None:
    # The header's torque check, in its numbers: C67500's shear yield
    # 26 ksi on the stems' least diameter; a parting blade's force k_c ×
    # width × feed, k_c 256 ksi, at .001 in/rev.
    stem = F["spigot"]["dia"][0] / IN
    t_yield = 26_000 * math.pi * stem**3 / 16
    assert t_yield == pytest.approx(1.11, abs=0.01)
    f_cut = 256_000 * P["blade_width_in"] * 0.001
    # Parting the tail stub on the lathe would drive this through the stems:
    # under 3x, so the stub is sawn at the bench.
    assert t_yield / (f_cut * P["tail_stub_dia_in"] / 2) < 3
    # Setup 4's only cut is into the bar, its torque from the jaws; the stems
    # carry the live centre's drag, under a snug, greased dead centre's
    # (10 lbf on the cone, μ .15, radius .03), the bound checked here.
    lathe4 = PLAN["setups"][3]
    assert lathe4["machine_ref"] == "pm-1127vf-lb"
    cuts = [op for op in lathe4["operations"] if op.get("tool") == "part"]
    assert [op["cut_diameter_mm"] for op in cuts] == ["{{process.bar_dia_mm}}"]
    drag = 10 * 0.15 * 0.03
    assert t_yield / drag >= 3
    assert 26_000 * math.pi * P["core_min_in"] ** 3 / 16 / drag >= 3
    # The tail stub and the core are sawn in the bench vise.
    bench = PLAN["setups"][4]
    assert [op.get("tool") for op in bench["operations"]][:2] == ["hacksaw", "hacksaw"]


def test_setup_4s_cut_keeps_the_live_centre() -> None:
    # The live centre of record (fixtures.live-centre-mt3) in the tail end:
    # the blade's tailstock-side face on the bar's face, the whole gear
    # between it and the centre.
    width = P["blade_width_in"]
    point = -P["z_spigot_end_in"] - width
    room = centre_tools.room_in(centre_tools.BLADE, point, P["core_min_in"] / 2, P["centre_mouth_in"])
    assert room >= centre_tools.ROOM_IN

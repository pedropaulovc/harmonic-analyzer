"""The alignment pinion drum's plan and CAM recipe agree with its model.

``cad/process/dt_alignment_pinion/cam.py`` writes its one-space program
itself; its ``context`` runs here on the drawing's requirement manifest with
no FreeCAD and no SolidWorks, and refuses any plan number that disagrees with
the drawing. The posted program is stood in for by the recipe's own lines
under the grbl post's spindle start, so every check the recipe declares runs
on them, and seeded faults show each check catches what it guards. The
plan's set-up arithmetic (the touch-offs, the index, the lengths, the
conditional reams MHA-DT-22's traveler points to) is recomputed from the
drawing, the shop and the arbor's plan.
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _live_centre
import _process_plans
import _shop_equipment
import cam_nc
import dt_alignment_pinion_spec as spec
import export_features

STEM = "dt_alignment_pinion"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
ARBOR = tomllib.loads(_process_plans.plan_path("dt_pinion_arbor").read_text(encoding="utf-8"))["parameters"]
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4
P = PLAN["parameters"]
F = FEATURES["features"]
TIPS = F["tips"]
TEETH_SETUP = next(s for s in PLAN["setups"] if isinstance(s.get("indexing"), dict))


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "drum.step")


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
    # Setup 3's zeros are off the vise: the file's first body line selects
    # G55 (the preamble stays in G54), and no other line changes the offset.
    lines = context["lines"]
    assert lines[0] == "G55"
    assert not {"G54", "G55", "G56", "G57", "G58", "G59"} & {w for line in lines[1:] for w in line.split()}


def test_the_program_runs_on_the_cutter_already_touched_off() -> None:
    assert RECIPE.LOAD_FIRST_TOOL == ()
    assert [name for name, _keys in RECIPE.PROGRAMS] == ["dt-alignment-pinion-01-teeth"]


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
        ("od_nominal_in", 0.75),
        ("drum_to_z_in", 6.00),
        ("x_start_in", -6.0),
        ("x_end_in", -0.01),
        ("neck_dia_in", 0.62),
        ("x_start_in", -6.9),
        ("rough_plunge_in", 0.045),
        ("y_clear_in", 0.01),
        ("cutter_rpm", 200),
        # A centre in a seat at the old .25 top (0.84 mm normal < 1 mm) or as
        # wide as the bore's mouth, an aim above max, or the cut run past end A,
        # brings the cutter's edge too close to the tailstock centre's cone.
        ("centre_seat_dia_max_in", 0.25),
        ("centre_seat_dia_max_in", 0.324),
        ("centre_seat_dia_in", 0.24),
        ("x_end_in", 0.05),
        # The span correction's gain is the stock-form cutter's, not 2 sin 20°.
        ("span_gain", 1.46),
    ],
)
def test_context_refuses_a_plan_number_off_the_drawing(key, value) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError):
        _context(plan)


def test_the_index_is_the_heads() -> None:
    head = SHOP["machines"]["bs-0"]
    # 40:1 worm: 40/32 is one turn and 4 spaces on a 16-hole circle.
    turns, holes = divmod(head["worm_ratio"] * 16 // spec.TEETH, 16)
    assert (turns, holes) == (1, 4)
    assert head["worm_ratio"] * 16 % spec.TEETH == 0
    assert 16 in head["plate_holes"]["A"]


def test_the_lengths_are_the_drawings() -> None:
    lo, hi = (v / IN for v in F["front_end"]["length"])
    assert lo <= P["length_aim_in"] <= hi
    # Turned and parted past the length, faced back to it at end B.
    assert P["length_aim_in"] < P["drum_to_z_in"] < P["neck_to_z_in"] < P["s2_out_in"]
    assert P["s2_out_in"] - P["neck_to_z_in"] > 0
    assert P["blank_z_in"] >= P["s2_out_in"] + P["grip_in"] + P["face_allowance_in"]
    # The two drillings meet: each 3.10 deep from its end, the length shorter
    # than their sum.
    assert 2 * P["drill_depth_in"] - F["front_end"]["length"][1] / IN >= 0.1
    assert P["drill_depth_in"] / 0.3125 <= 10.0
    # The P1 plunges square the drum's end and reach the AR tool's start, each
    # overlapping the last.
    plunges = [P[f"groove_plunge_{i}_z_in"] for i in range(1, 5)]
    assert plunges[0] == P["drum_to_z_in"]
    assert all(0 < b - a < P["blade_width_in"] for a, b in zip(plunges, plunges[1:]))
    assert plunges[-1] + P["blade_width_in"] > P["neck_ar_start_z_in"]
    # The tips' aim inside the drawing's band; the neck inside the root.
    tlo, thi = (v / IN for v in TIPS["dia"])
    assert tlo <= P["od_aim_in"] <= thi
    assert P["neck_dia_in"] / 2 < P["od_nominal_in"] / 2 - P["plunge_in"]


def test_the_span_correction_is_the_drawings_band() -> None:
    lo, hi = (v / IN for v in TIPS["span"])
    assert P["span_mid_in"] == pytest.approx((lo + hi) / 2, abs=1e-4)
    assert TIPS["span_teeth"] == 3


def test_the_probe_numbers_are_the_probes() -> None:
    probe = _shop_equipment.load()["cnc"]["touch-probe"]
    radius = P["probe_radius_mm"] / IN
    assert radius == pytest.approx(probe["effective_tip_dia_mm"] / 2 / IN, abs=1e-4)
    assert P["x_probe_set_in"] == pytest.approx(radius, abs=1e-4)


def test_the_reams_are_the_arbors() -> None:
    # MHA-DT-22's traveler sends the drum back for Ops 310-330: the sizes
    # and depths here are the arbor plan's.
    assert P["tight_ream_in"] == ARBOR["drum_tight_ream_in"]
    assert P["ream_max_in"] == ARBOR["drilled_bore_max_in"]
    assert P["ream_reach_in"] == ARBOR["drum_ream_reach_in"] <= P["drill_depth_in"]
    # The reamer from each end overlaps itself at the longest drum.
    assert 2 * P["ream_reach_in"] > F["front_end"]["length"][1] / IN
    assert P["front_ream_depth_in"] == ARBOR["drum_front_ream_depth_in"]
    blo, bhi = (v / IN for v in F["bore"]["dia"])
    assert blo <= P["tight_ream_in"] <= P["ream_max_in"] <= bhi + 1e-4


def test_the_ar_tools_cuts_at_end_a_keep_the_dead_centre() -> None:
    """Setup 2's AR tool at end A against the live centre of record
    (fixtures.live-centre-mt3), its point in end A's Ø.20 seat: the tool's
    3/8 holder under a 60° TCGT for brass (insert-tcgt-21-51-hal), its trailing edge
    rising 30° behind the point on end A's rim, reaches the centre's nose, so
    Setup 2 keeps the dead centre; a smaller centre that clears it fails here.
    Setup 4's blade works at the drum's far end, 6 in from end A, out of the
    centre's reach."""
    centre = _live_centre.load()
    cuts = {
        "Op 30, the drum's rough pass from Z0": P["rough_dia_in"] / 2,
        "Op 60, the drum's finish pass from Z0": TIPS["dia"][0] / IN / 2,
    }
    for op, radius in cuts.items():
        room = centre.tool_clearance_in(0.0, radius, 3 / 8, 30.0, P["centre_seat_dia_in"])
        assert room < 0.03, op


def _drilled_depth(setup: dict, slips_in: tuple[float, ...]) -> float:
    """State walk of a drum-drilling setup (README "State walk for step
    order"): the drum snug on its tips with nothing behind it slides back
    under the 5/16's push, ``slips_in[i]`` on the i-th run of the drill (the
    first to the printed depth, each later one on by the printed remedy).
    After each run the AR's touch reads the drum's total slide; the remedy
    drills on by what the reading moved since the last touch, and the check
    passes once a touch reads within .002 of the last. Return how deep the
    hole goes into the drum from the drilled end."""
    drill = next(op for op in setup["operations"] if op.get("tool") == "drill")
    assert "light pecks" in drill["instruction"] and "AR tool's point on end" in drill["instruction"]
    check = drill["inspection"]
    quill, back, last = P["drill_depth_in"], 0.0, 0.0
    for slip in slips_in:
        back += slip
        if back - last <= 0.002:
            break
        assert "plus it" in check and "within .002 of the last reading, else drill on by the new difference" in check
        quill += back - last
        last = back
    else:
        raise AssertionError(f"the drum still sliding after {len(slips_in)} runs")
    return quill - back


def test_the_two_holes_meet_whatever_the_push() -> None:
    """Tailstock thrust (standing page; owner ruling 2026-12-06): Setups 5 and
    6 hold the drum snug on paper with nothing behind it. A slide back under
    the drill would shorten each hole; the touch after each drill and the
    drill run on by the slip, touched again until it stops moving, keep the
    two holes meeting in the longest drum (a slip of .07 at each end with no
    remedy would leave them apart)."""
    s5, s6 = (s for s in PLAN["setups"] if "drum on its teeth" in s["title"])
    longest = F["front_end"]["length"][1] / IN
    for slips in ((0.0,), (0.03, 0.0), (0.07, 0.01, 0.001), (0.15, 0.03, 0.005, 0.0)):
        assert _drilled_depth(s5, slips) + _drilled_depth(s6, slips) > longest, slips
    assert 2 * (P["drill_depth_in"] - 0.07) < longest


def test_advisory_fixes_for_mouths_level_dry_check_and_ream_floor() -> None:
    """Issue #4121: Ops 230/280 lightly deburr instead of cutting unused 60°
    seats; Op 100 checks vertical-plane swivel level; Op 140 runs a dry
    spindle-stopped tailstock clearance check at X0 Y0 Z0; Ops 320/330 accept
    from the .3125 drawing floor rather than the .3130 reamer setting aim."""
    ops = [op for setup in PLAN["setups"] for op in setup.get("operations", ())]
    assert ops[9]["gauge_checks"] == [{"gauge": "mill-z-dro", "offset_band_mm": [-0.0254, 0.0254]}]
    assert "vertical plane" in ops[9]["inspection"]
    assert "X0.0000" in ops[13]["instruction"] and "spindle stopped" in ops[13]["instruction"].lower()
    assert "tailstock" in ops[13]["inspection"]
    for idx in (23, 28):  # Ops 240 and 290
        assert ops[idx]["tool"] == "deburr"
        assert ".010 MAX" in ops[idx]["instruction"]
    assert "crawl" in ops[27]["instruction"]  # Op 280 breakthrough easing
    assert "{{cad.bore_dia_min_in:.4dot}}" in ops[32]["inspection"]  # Op 330
    assert "{{cad.bore_dia_min_in:.4dot}}" in ops[33]["inspection"]  # Op 340
    diagrams = _process_plans.plan_path(STEM).parent / "diagrams"
    for svg_name in ("face-a.svg", "rough.svg", "turn.svg", "face-b.svg"):
        assert "(schematic)" in (diagrams / svg_name).read_text(encoding="utf-8"), svg_name

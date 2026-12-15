"""The keyed arbor's CAM recipe agrees with its model and plan.

``cad/process/dt_cone_gear_tl_keyed_arbor/cam.py`` writes its witness flat,
its keyseat roughing and its walls programs itself; its ``context`` runs here
on the drawing's requirement manifest with no FreeCAD and no SolidWorks, and
refuses any plan number that disagrees with the model, the shop or the
holding. The posted programs are stood in for by the recipe's own lines under
the grbl post's tool-change block, so every check the recipe declares runs on
them, and seeded faults show each check catches what it guards.
"""

from __future__ import annotations

import copy
import math
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _live_centre
import _process_plans
import cam_nc
import dt_cone_gear_tl_arbor_clock_stack as clock
import dt_cone_gear_tl_keyed_arbor_spec as spec
import export_features

STEM = "dt_cone_gear_tl_keyed_arbor"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
IN = 25.4


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "arbor.step")


@pytest.fixture(scope="module")
def context() -> dict:
    return _context()


def _post(ctx: dict, out: Path) -> None:
    """Each program as the runtime posts it: the grbl preamble, an M6 block
    (M5, the operator's %msg, M6, M3) where the program loads its tool, else
    the M3 alone, then its lines, the feeds in in/min."""
    jobs = {op[0]: job for job in ctx["jobs"] for op in job["ops"]}
    lines_of = {op[0]: op[2] for job in ctx["jobs"] for op in job["ops"]}
    for name, keys in RECIPE.PROGRAMS:
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        for key in keys:
            job = jobs[key]
            number = ctx["numbers"][job["tool"]]
            if name in RECIPE.LOAD_FIRST_TOOL:
                text += [
                    "M5",
                    f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                    f"M6 T{number}",
                ]
            text.append(f"M3 S{job['rpm']:g}")
            text += [
                line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}")
                for line in lines_of[key]
            ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.prepare_for_sender(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_reads_the_model_and_the_shop(context) -> None:
    assert context["numbers"] == {"em-quarter": 1, "em-one": 2}
    names = [name for name, _keys in RECIPE.PROGRAMS]
    assert names[:2] == [
        "dt-cone-gear-tl-keyed-arbor-01-flat",
        "dt-cone-gear-tl-keyed-arbor-02-keyseat",
    ]
    assert names[2:] == [
        f"dt-cone-gear-tl-keyed-arbor-{k + 3:02d}-walls-{round(w * 10000):04d}"
        for k, w in enumerate(RECIPE.WALL_WIDTHS_IN)
    ]
    # The walls step no wider than note 1's clearance band, so the first
    # program the key enters leaves it inside the band.
    steps = {
        round(b - a, 6) for a, b in zip(RECIPE.WALL_WIDTHS_IN, RECIPE.WALL_WIDTHS_IN[1:])
    }
    assert steps == {round(spec.KEY_CLEARANCE_MM[1] / IN, 6)}
    # The keyseat's floor gives S mid-band on the seat's nominal.
    s_low, s_high = FEATURES["features"]["keyseat"]["s"]
    floor = PLAN["parameters"]["keyseat_floor_z_mm"]
    assert floor + spec.SEAT_DIA == pytest.approx((s_low + s_high) / 2, abs=1e-3)


def test_the_printed_blank_bores_are_the_specs() -> None:
    """Op 90 accepts the seat on its band because every keyed blank's
    printed bore then has note 1's clearance: the bores it prints are the
    spec's, and the seat band sits between them less the clearance."""
    p = PLAN["parameters"]
    assert p["blank_bore_min_in"] * IN == pytest.approx(spec.BORE_MIN_MM, abs=1e-4)
    assert p["blank_bore_max_in"] * IN == pytest.approx(spec.BORE_MAX_MM, abs=1e-4)
    seat_low, seat_high = FEATURES["features"]["seat"]["dia"]
    assert seat_high <= spec.BORE_MIN_MM + 1e-6
    assert spec.BORE_MAX_MM - seat_low <= spec.SEAT_CLEARANCE_MM[1] + 1e-6


def test_the_y0_centre_find_agrees_to_the_clock_stack() -> None:
    """Op 190 accepts the seat's latched middle (Reading a size) on the
    centring the kit's keyway clock stack books for the keyseat."""
    centring = PLAN["parameters"]["probe_centring_in"] * IN
    assert centring == pytest.approx(clock.KEYSEAT_CENTRING, abs=1e-6)


def test_the_recipes_programs_pass_every_check_they_declare(context, tmp_path) -> None:
    _post(context, tmp_path)
    assert _findings(context, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(context), tmp_path)
    assert set(times) == {name for name, _keys in RECIPE.PROGRAMS}


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("arbor_length_mm", 76.0, "arbor_length_mm"),
        ("grip_inset_mm", 50.0, "grip_inset_mm"),
        ("jaw_top_over_seat_mm", 6.0, "jaw_top_over_seat_mm"),
        ("jaw_grip_mm", 11.0, "jaw_grip_mm"),
        ("flat_z_mm", 1.6, "flat_z_mm"),
        ("neck_inprocess_max_in", 0.51, "neck"),
        ("flat_entry_x_mm", -31.0, "flat_entry_x_mm"),
        ("flat_pass_y_mm", 0.5, "flat_pass_y_mm"),
        ("flat_pass_y_mm", 4.3, "flat_pass_y_mm"),
        ("em_quarter_projection_mm", 6.0, "em_quarter_projection_mm"),
        ("keyseat_floor_z_mm", -1.0, "keyseat_floor_z_mm"),
        ("keyseat_entry_x_mm", -18.0, "keyseat_entry_x_mm"),
        ("keyseat_level_count", 3, "keyseat_level_count"),
        ("keyseat_level_mm", 0.36, "keyseat_level_mm"),
        ("rough_width_mm", 1.55, "rough_width_mm"),
        ("wall_width_step_in", 0.001, "wall_width"),
        ("em_one_projection_mm", 9.0, "em_one_projection_mm"),
        ("centre_touch_z_mm", 2.0, "centre_touch_z_mm"),
        # Lower on the seat's flank: the Zero tab's 2 mm back-off meets the jaw.
        ("centre_touch_z_mm", -1.5, "back-off"),
        ("zero_retract_mm", 2.5, "back-off"),
        ("centre_touch_y_mm", 3.8, "centre_touch_y_mm"),
        ("centre_touch_y_mm", 5.8, "centre_touch_y_mm"),
        ("centre_far_y_mm", 8.9187, "centre_far_y_mm"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def _on_parallel(height_mm: float) -> dict:
    """The plan on another parallel, its grip and jaw-top numbers restated to
    agree, so only the hold itself is judged."""
    plan = copy.deepcopy(PLAN)
    p = plan["parameters"]
    p["jaw_top_over_seat_mm"] += p["parallel_height_mm"] - height_mm
    p["jaw_grip_mm"] += p["parallel_height_mm"] - height_mm
    p["parallel_height_mm"] = height_mm
    return plan


def test_a_parallel_that_lifts_the_grip_out_of_the_jaws_is_refused() -> None:
    """A 1-1/2 in parallel would leave more air over the jaws than the rule's
    1-3/8 but stand the Ø.61 grip's middle .0355 over their tops: the jaws
    would lift it."""
    with pytest.raises(ValueError, match="middle"):
        _context(_on_parallel(1.5 * IN))


def test_a_grip_under_the_shops_vise_limits_is_refused() -> None:
    """The jaws must hold the grip at least the shop's least grip deep."""
    shop = copy.deepcopy(SHOP)
    shop["limits"]["vise_grip_min_mm"] = 10.5
    with pytest.raises(ValueError, match="vise limits"):
        RECIPE.context(FEATURES, PLAN, shop, "arbor.step")


def _seed(ctx: dict, key: str, pick, change) -> dict:
    """``ctx`` with the first line of operation ``key`` that ``pick`` accepts
    replaced by ``change(line)``."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    index = next(i for i, line in enumerate(lines) if pick(line))
    lines[index] = change(lines[index])
    return seeded


@pytest.mark.parametrize(
    ("key", "pick", "change", "check"),
    [
        # The flat run on past its end into the grip.
        (
            "flat",
            lambda line: line.startswith("G1 X-39.751"),
            lambda line: line.replace("X-39.751", "X-40.500"),
            "keep_out",
        ),
        # The flat cut short of its end.
        (
            "flat",
            lambda line: line.startswith("G1 X-39.751"),
            lambda line: line.replace("X-39.751", "X-37.000"),
            "cleared",
        ),
        # The keyseat's end radius run into the shoulder.
        (
            "keyseat",
            lambda line: line.startswith("G1 X-22.860"),
            lambda line: line.replace("X-22.860", "X-23.600"),
            "keep_out",
        ),
        # A walls program's wall cut wider than its width.
        (
            "walls_0605",
            lambda line: line.startswith("G1 X-15.240"),
            lambda line: "G1 X-15.240 Y0.290 F{feed}",
            "bounds",
        ),
        # The last level taken deeper than the floor.
        (
            "keyseat",
            lambda line: line.startswith("G1 Z-1.092"),
            lambda line: line.replace("Z-1.092", "Z-1.150"),
            "depth",
        ),
        # The way down rapided into the pilot.
        (
            "keyseat",
            lambda line: line.startswith("G1 Z-0.273"),
            lambda line: "G0 Z-0.273",
            "rapid",
        ),
    ],
)
def test_a_seeded_fault_in_a_program_is_caught(
    context, tmp_path, key, pick, change, check
) -> None:
    seeded = _seed(context, key, pick, change)
    _post(seeded, tmp_path)
    assert check in {finding.check for finding in _findings(seeded, tmp_path)}


# Each tool's body toward the tailstock past its point, and its trailing
# edge's rise, from the shop's records: the AR's 3/8 holder under a 60° TCMT
# (insert-tcmt-21-51-hfp), the 5/16 threading bit's 60° point on its middle
# (threading-bits-lms-6685), the P1 blade square.
AR_WIDTH_IN, AR_RISE_DEG = 3 / 8, 30.0
BIT_WIDTH_IN, BIT_RISE_DEG = 5 / 32, 60.0


def test_the_ar_tools_cuts_at_the_thread_end_keep_the_dead_centre() -> None:
    """The AR tool's point on the faced end (Z0) in Ops 50, 60 and 90: its
    body, rising behind the point, reaches the live centre of record
    (fixtures.live-centre-mt3), so Ops 40-90 run on the dead centre; a
    smaller centre that clears it fails here."""
    centre = _live_centre.load()
    p = PLAN["parameters"]
    cuts = {
        "Op 50, the grip's pass from Z0": p["grip_aim_in"] / 2,
        "Ops 60 and 90, the passes from Z0 at the thread's major": p["thread_major_min_in"] / 2,
    }
    for op, radius in cuts.items():
        room = centre.tool_clearance_in(
            0.0, radius, AR_WIDTH_IN, AR_RISE_DEG, p["centre_mouth_in"]
        )
        assert room < 0.03, op


def test_the_relief_thread_and_part_off_clear_the_live_centre() -> None:
    """Ops 100-120 on the live centre of record, its point seated in the
    centre drill's mouth: each tool, from its point to its tailstock-side
    end, leaves it .03 or more; a larger centre that fouls one fails here."""
    centre = _live_centre.load()
    p = PLAN["parameters"]
    rim = p["thread_major_min_in"] / 2  # the thread end's rim at its least
    # 1/4-28 single-pointed at 29° on the compound: at full depth the point
    # runs depth × tan 29° nearer the chuck than the DRO.
    depth = 0.61343 / 28
    full = p["thread_start_z_in"] - depth * math.tan(math.radians(29))
    cuts = {
        "Op 100, the blade's chuck-side face on the rim": (0.0, rim, p["blade_width_in"], 0.0),
        "Op 110, the threading bit's dry run at the major": (
            p["thread_start_z_in"], rim, BIT_WIDTH_IN, BIT_RISE_DEG
        ),
        "Op 120, the threading bit at full depth": (full, rim - depth, BIT_WIDTH_IN, BIT_RISE_DEG),
    }
    for op, (point, radius, width, rise) in cuts.items():
        room = centre.tool_clearance_in(point, radius, width, rise, p["centre_mouth_in"])
        assert room >= 0.03, op

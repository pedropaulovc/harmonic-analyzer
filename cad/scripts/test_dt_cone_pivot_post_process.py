"""The cone pivot post's CAM recipe agrees with its model and plan.

``cad/process/dt_cone_pivot_post/cam.py`` writes every path itself; its
``context`` runs here on the drawing's requirement manifest (the features
the post's export binds) with no FreeCAD and no SolidWorks, and refuses any
plan number that disagrees with the model, the shop or the holding. The
posted programs are stood in for by the recipe's own section lines under
the grbl post's tool-change block, so every check the recipe declares runs
on them, and seeded faults show each check catches what it guards.
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path

import pytest

import _cam_programs
import _gcode
import _live_centre_tools as centre_tools
import _process_plans
import cam_nc
import export_features

STEM = "dt_cone_pivot_post"
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
SHOP = _process_plans.load_shop()
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)
PROGRAM_NAMES = {name for name, _groups in RECIPE.PROGRAMS}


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
        text = [f"({name})", f"({ctx['comment']})", "(Begin preamble)", "G17 G90", "G20", "G54"]
        for (key,) in groups:
            job = sections[key]
            number = ctx["numbers"][job["tool"]]
            text += [
                "M5",
                f"%msg TOOL CHANGE: T{number} {ctx['names'][job['tool']]}, SET SPINDLE TO {job['rpm']:g} RPM",
                f"M6 T{number}",
                f"M3 S{job['rpm']:g}",
                *(line.format(feed=f"{job['feed']:.3f}", plunge=f"{job['plunge']:.3f}") for line in lines_of[key]),
            ]
        text += ["M5", "G17 G90", "M2"]
        (out / f"{name}.nc").write_text("\n".join(map(_gcode.to_inches, _gcode.resume_after_tool_changes(text))) + "\n", encoding="utf-8")


def _findings(ctx: dict, out: Path) -> list:
    return cam_nc.verify(RECIPE.expectations(ctx), out)


def test_context_accepts_the_plan_and_numbers_the_tools(ctx) -> None:
    assert ctx["numbers"] == {
        "endmill-1-2": 1,
        "endmill-carbide-3fl-1-4": 2,
        "spot": 3,
        "drill-27-64": 4,
        "reamer-4385": 5,
        "drill-m-taper-length": 6,
    }
    assert RECIPE.LOAD_FIRST_TOOL == tuple(name for name, _groups in RECIPE.PROGRAMS)


def test_the_plan_is_an_enrolled_traveler_and_cam_stem() -> None:
    assert PLAN["revision"] != "placeholder"
    assert STEM in _process_plans.enrolled_stems()
    assert STEM in _cam_programs.CAM_STEMS
    # Fit audit 2026-11-23 F02: both .4385 bores print the reamer's size with
    # no band and their journals are turned to them, so no GO/NO-GO pins.
    refs = {t["ref"] for t in PLAN["tools"]}
    assert not any(ref.startswith("zz-pins") for ref in refs)


def test_every_run_names_a_program_the_recipe_posts() -> None:
    """Each op that runs a file names one of the recipe's programs, and every
    program is run by some op."""
    run = set()
    for setup in PLAN["setups"]:
        for op in setup.get("operations", ()):
            text = op.get("instruction", "")
            run |= {name for name in PROGRAM_NAMES if f"Run {name}" in text}
    assert run == PROGRAM_NAMES


def test_the_recipes_programs_pass_every_check_they_declare(ctx, tmp_path) -> None:
    _post(ctx, tmp_path)
    assert _findings(ctx, tmp_path) == []
    times = cam_nc.cycle_times(RECIPE.expectations(ctx), tmp_path)
    assert set(times) == PROGRAM_NAMES


def test_the_mounting_holes_go_right_through_from_the_top(ctx) -> None:
    """One drill from the counterbore floor, its full diameter .04 past the
    foot: no second half from the foot to meet (owner default (B),
    2026-12-09), and its point stops above the vise bed under the parallels."""
    p = PLAN["parameters"]
    cbore = FEATURES["features"]["mount_east_counterbore"]["depth"]
    height = FEATURES["features"]["body"]["height_nominal"]
    between = height - (cbore[0] + cbore[1]) / 2
    assert p["m_hole_mm"] - between == pytest.approx(1.016, abs=0.01)
    drill = next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == "mount_drill")
    deepest = min(float(line.split("Z")[1].split()[0]) for line in drill if line.startswith("G1 Z"))
    assert -height - p["foot_parallel_mm"] < deepest < -height - p["m_past_mm"]


@pytest.mark.parametrize(
    ("key", "value", "detail"),
    [
        ("journal_height_in", 1.52, "journal_height_in"),
        ("journal_x_in", 2.25, "journal_x_in"),
        ("separation_aim_in", 1.709, "separation band"),
        ("crank_x_in", 0.54, "crank_x_in"),
        ("south_face_in", 2.0, "south_face_in"),
        ("north_face_in", 0.85, "north_face_in"),
        ("pad_face_in", 0.83, "pad_face_in"),
        ("crank_bore_depth_in", 2.85, "crank_bore_depth_in"),
        ("journal_bore_depth_in", 1.66, "journal_bore_depth_in"),
        ("cross_bore_top_in", 0.9, "cross_bore_top_in"),
        ("socket_top_in", 0.79, "socket_top_in"),
        ("cross_bore_bottom_in", 0.01, "cross_bore_bottom_in"),
        ("helix_pitch_in", 0.04, "helix_pitch_in"),
        ("face_step_mm", 0.3, "face_step_mm"),
        ("ream_past_mm", 1.0, "ream_past_mm"),
        ("spot_dia_mm", 3.2, "spot_dia_mm"),
        ("m_hole_mm", 88.0, "m_hole_mm"),
        ("m_hole_in", 3.50, "m_hole_mm"),
        ("m_rpm", 1030, "deep-hole rpm"),
        ("m_feed_mm", 78.74, "m_feed_mm"),
        ("foot_parallel_mm", 10.0, "foot_parallel_mm"),
        ("vise_jaw_height_mm", 50.0, "vise_jaw_height_mm"),
        ("carrier_grip_min_in", 0.625, "carrier does not close"),
        ("carrier_width_in", 0.75, "carrier is wider"),
    ],
)
def test_a_plan_number_off_the_model_or_shop_is_refused(key, value, detail) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"][key] = value
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_a_peck_over_one_drill_diameter_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["m_peck_in"] = 0.32
    plan["parameters"]["m_peck_mm"] = 0.32 * 25.4
    with pytest.raises(ValueError, match="over one M drill diameter"):
        _context(plan)


def test_a_drill_point_on_the_vise_bed_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"]["foot_parallel_in"] = 0.1
    plan["parameters"]["foot_parallel_mm"] = 0.1 * 25.4
    with pytest.raises(ValueError, match="vise bed"):
        _context(plan)


def test_a_cut_diameter_off_its_shop_tool_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    for setup in plan["setups"]:
        for op in setup.get("operations", ()):
            for milling in op.get("milling_cuts", ()):
                if milling["name"] == "journal drill":
                    milling["cutter_dia_mm"] = 10.0
    with pytest.raises(ValueError, match="not its tool's"):
        _context(plan)


def test_a_drill_feed_off_its_shop_setting_is_refused() -> None:
    plan = copy.deepcopy(PLAN)
    for setup in plan["setups"]:
        for op in setup.get("operations", ()):
            for milling in op.get("milling_cuts", ()):
                if milling["name"] == "crank ream":
                    milling["feed_mm_min"] = 50.0
    with pytest.raises(ValueError, match="not its setting's"):
        _context(plan)


def test_a_reamer_off_the_bore_band_is_refused() -> None:
    shop = copy.deepcopy(SHOP)
    shop["tools"]["reamer-4385"] = {**shop["tools"]["reamer-4385"], "diameter_mm": 11.2}
    plan = copy.deepcopy(PLAN)
    for setup in plan["setups"]:
        for op in setup.get("operations", ()):
            for milling in op.get("milling_cuts", ()):
                if milling["name"] in ("crank ream", "journal ream"):
                    milling["cutter_dia_mm"] = 11.2
    with pytest.raises(ValueError, match="outside a bore's band"):
        _context(plan, shop)


def _seed(ctx: dict, key: str, old: str, new: str) -> dict:
    """``ctx`` with the first line ``old`` of operation ``key`` replaced."""
    seeded = copy.deepcopy(ctx)
    lines = next(op[2] for job in seeded["jobs"] for op in job["ops"] if op[0] == key)
    assert old in lines, (key, old, lines[:8])
    lines[lines.index(old)] = new
    return seeded


def _line(ctx: dict, key: str, start: str, index: int = 0) -> str:
    lines = next(op[2] for job in ctx["jobs"] for op in job["ops"] if op[0] == key)
    return [line for line in lines if line.startswith(start)][index]


@pytest.mark.parametrize(
    ("key", "start", "index", "new", "check"),
    [
        # The crank bore drilled off the separation's aim.
        ("crank_drill", "G0 X", 0, "G0 X40.000 Y0.000", "holes"),
        # The journal drill stopped inside the lower pad.
        ("journal_drill", "G1 Z", -1, "G1 Z-15.000 F{feed}", "holes"),
        # The reamer rapided out of the crank bore.
        ("crank_ream", "G1 Z", 1, "G0 Z51.648", "feed_out"),
        # The cross-bore helix turned climb (G3) inside the hole.
        ("cross_bore", "G2 X", 0, ("G2", "G3"), "cut"),
        # A mounting hole from the top moved into the moving jaw.
        ("mount_drill", "G0 X", 0, "G0 X0.000 Y30.000", "keep_out"),
        # The M drill's first peck taken 13.9 deep, over the one-diameter peck.
        ("mount_drill", "G1 Z", 0, "G1 Z-20.000 F{feed}", "pecks"),
        # The journal bore moved past the top face, into the tailstock end.
        ("journal_drill", "G0 X", 0, "G0 X60.000 Y0.000", "keep_out"),
    ],
)
def test_a_seeded_fault_in_the_program_is_caught(ctx, tmp_path, key, start, index, new, check) -> None:
    old = _line(ctx, key, start, index)
    seeded = _seed(ctx, key, old, old.replace(*new) if isinstance(new, tuple) else new)
    _post(seeded, tmp_path)
    assert {finding.check for finding in _findings(seeded, tmp_path)} >= {check}


# The live centre of record (fixtures.live-centre-mt3) in the faced end,
# against each tool's whole profile (_live_centre_tools). Each tool's point:
# its reach past the faced end (negative: over the work) and its radius.
F = FEATURES["features"]
P = PLAN["parameters"]
IN = 25.4


def _live_ops() -> dict[str, tuple[centre_tools.Tool, float, float]]:
    width = P["blade_width_in"]
    sleeve_r = (F["crank_boss"]["cross_bore_dia"][0] / IN - 0.003) / 2
    return {
        "Op 40: the head roughed from the free end": (centre_tools.AR, 0.0, P["head_rough_in"] / 2),
        "Op 50: the head finished from the top face": (
            centre_tools.AR,
            -P["top_spigot_in"],
            F["head"]["dia"][0] / IN / 2,
        ),
        "Op 120: the body roughed from the end": (centre_tools.AR, 0.0, P["body_rough_in"] / 2),
        "Op 130: the body finished from the end": (
            centre_tools.AR,
            0.0,
            F["body"]["dia"][0] / IN / 2,
        ),
        "Op 460: the sleeve turned from the end": (centre_tools.AR, 0.0, sleeve_r),
        "Op 480: the blade touched on the sleeve's rim": (centre_tools.BLADE, 0.0, sleeve_r),
        "Op 480: the sleeve parted": (
            centre_tools.BLADE,
            -F["crank_boss"]["sleeve_length"][1] / IN - width,
            P["part_neck_in"] / 2,
        ),
    }


@pytest.mark.parametrize("op", sorted(_live_ops()))
def test_the_head_the_body_and_the_sleeve_keep_the_live_centre(op: str) -> None:
    tool, point, radius = _live_ops()[op]
    assert centre_tools.room_in(tool, point, radius, P["centre_mouth_in"]) >= centre_tools.ROOM_IN


def test_the_spigots_are_turned_on_the_dead_centre() -> None:
    # Ops 60 and 140: the AR tool's passes start at the end, down to the
    # spigot's Ø.50 (±.01), its tailstock side then past the end where the
    # live centre's nose is; the spigot's largest leaves the most room.
    radius = (P["spigot_dia_in"] + 0.01) / 2
    assert centre_tools.room_in(centre_tools.AR, 0.0, radius, P["centre_mouth_in"]) < centre_tools.ROOM_IN


@pytest.mark.parametrize("feature", ["cone_boss", "crank_boss"])
def test_the_bond_window_holds_note_4_at_every_reading(feature: str) -> None:
    # Ops 250/290/330 accept a hole while its window stays bond_window_min_in
    # wide or more; Ops 380/410/460 turn the piece between the hole's
    # largest less .003 and its smallest less .0005, aiming at the readings'
    # mean less bond_aim_in. Every piece reading against every hole reading
    # then stays in note 4's band.
    lo, hi = (v / IN for v in F[feature]["bond_clearance"])
    spread = (hi - lo) - P["bond_window_min_in"]
    assert spread >= 0
    for small in (0.0, spread / 2, spread):
        hole_min, hole_max = 0.860, 0.860 + small
        window = (hole_max - hi, hole_min - lo)
        assert window[0] <= window[1] + 1e-9
        aim = (hole_min + hole_max) / 2 - P["bond_aim_in"]
        assert window[0] - 1e-9 <= aim <= window[1] + 1e-9
        for piece in window:
            for hole in (hole_min, hole_max):
                assert lo - 1e-9 <= hole - piece <= hi + 1e-9


def test_vise_setups_declare_centred_pm6_holds() -> None:
    """Setups 16 and 17 stand directly on the PM 6 in vise bed (no parallels)
    and declare full vise_hold tables instead of bypassing vise_holding.

    Setup 17 note: prechips' prismatic grip-fraction check credits the full
    44.95 mm jaw height, whereas actual jaw contact is the Ø.86 (21.844 mm,
    23.0 % of 95.00 mm max height) crank-boss faces recorded in beam.clamp_mm.
    That bearing is well over limits.vise_grip_min_mm (6 mm) and Setup 17 runs
    axial-only drilling straight down onto the vise bed."""
    vise = SHOP["workholding"]["vise-pm-6"]
    jaw_width = vise["jaw_width_mm"]
    jaw_height = vise["jaw_height_mm"]
    grip_min = SHOP["limits"]["vise_grip_min_mm"]
    body_dia = F["body"]["nominal_dia"]
    boss_dia = F["crank_boss"]["nominal_dia"]
    vise_setups = [
        setup
        for setup in PLAN["setups"]
        if setup.get("machine_ref") == "pm-30mv" and "/ vise" in setup.get("machine", "")
    ]
    assert len(vise_setups) == 2
    s16, s17 = vise_setups
    for setup, along in ((s16, body_dia), (s17, boss_dia)):
        hold = setup["vise_hold"]
        assert isinstance(hold, dict)
        assert hold["vise"] == "vise-pm-6"
        assert hold["parallel_height_mm"] == 0
        assert hold["jaw_offset"] == "centred"
        assert hold["overhang_mm"][0] == pytest.approx(-(jaw_width - along) / 2, abs=0.01)
    assert s16["vise_hold"]["across_jaws_mm"] == "{{cad.body_dia_mm}}"
    assert s17["vise_hold"]["across_jaws_mm"] == "{{cad.crank_boss_faces_length_mm}}"
    # Setup 17 actual vertical bearing on the circular crank boss faces:
    lo, hi = s17["beam"]["clamp_mm"]
    assert hi - lo == pytest.approx(boss_dia, abs=0.01)
    assert hi <= jaw_height + 0.01
    assert hi - lo >= grip_min
    s17_cuts = [
        cut
        for op in s17.get("operations", ())
        for cut in op.get("milling_cuts", ())
    ]
    assert s17_cuts and all(cut["kind"] == "drill" for cut in s17_cuts)

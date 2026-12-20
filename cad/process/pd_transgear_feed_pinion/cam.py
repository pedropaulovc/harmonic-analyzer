"""FreeCAD CAM recipe for MHA-PD-10, the feed pinion sleeve: the D-flat and
one tooth space.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The tooth count,
plunge, outside, length and the flat's depth come from the feature export;
the cuts' X stations, the rough plunge, the flat's pass stations and the
clear positions from ``plan.toml`` ``[parameters]``; the speeds and feeds
from the shop (the 1/4 in end mill's 1018 row, the gear-cutting row for
32DP in 1018). The paths are written here (``rt.custom``): straight lines.

Route (``plan.toml``): the turned and bored piece's 1/2 in stub in the BS-0
dividing head's 3-jaw, level at the table's left end, the head's tailstock
centre in the nose bore's mouth. pd-transgear-feed-pinion-01-flat loads the
1/4 in end mill and sweeps the D-flat across the boss in two passes;
pd-transgear-feed-pinion-02-teeth runs on the 32DP #8 cutter on the 1 in
stub arbor, on the operator's side, and cuts one tooth space; the operator
indexes the head one space and runs it again, 12 times.

Work frame (G55): X0 the nose (the 3D probe), +X toward the tail. For 01,
Y0 and Z0 on the head's axis (the probe on the tips). For 02 the cutter is
zeroed itself: Z0 its central plane on the axis (from a 1-2-3 block whose
height the probe read), Y0 its tooth tip on the drawing's outside diameter
(the measured diameter allowed for), +Y into the piece.

Toolpath rules (machining-dfm "Cutter plan"): the flat's passes run across
the boss along Y from air to air at the flat's depth, the first leaving the
wall straight; the gear cutter turns M3 on the operator's side, so its teeth
run +X at the piece and the feed is +X, conventional, thrusting the piece
toward the tailstock's centre. Each tooth pass enters by Y, at the slower
entry feed, with the cutter's centre behind the rear face, then feeds along
X until the space is at full depth to the drawing's least full-depth length.
"""

from __future__ import annotations

from typing import Any

STEM = "pd_transgear_feed_pinion"
COMMENT = "MHA-PD-10 feed pinion sleeve"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("pd-transgear-feed-pinion-01-flat", ("flat",)),
    ("pd-transgear-feed-pinion-02-teeth", ("space",)),
)
# 01 loads the 1/4 end mill from the tool setter; 02 runs on the gear cutter
# already on its arbor and touched off, which the setter cannot measure.
LOAD_FIRST_TOOL: tuple[str, ...] = ("pd-transgear-feed-pinion-01-flat",)
# Rule T-grip (cad/config/shop-equipment cnc.toml cnc.vise-grip):
# cam:pd_transgear_feed_pinion fails on a vise setup off the parallels the
# rule picks.
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("endmill", "cutter")
# Setup 2's zeros are off the vise (standing "A zero off the vise", owner
# 2026-12-19): both files run in G55, their first line selects it.
WORK_OFFSETS = {"flat": "G55", "space": "G55"}
SETTING = "gear-cutter-32dp-1018"
FLAT_SETTING = "endmill-carbide-3fl-1-4-lathe-1018"
ENDMILL_NUMBER = 2
IN = 25.4
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_IN = 0.0001
# The stock box FreeCAD's Job wants round the model: this far past it.
STOCK_MARGIN_MM = 5.0


def _r(value: float) -> float:
    return round(value, 4)


def _mm(inches: float) -> float:
    """A plan inch number on the posted file's four-place inch grid, in mm."""
    return round(inches, 4) * IN


def _space(x_start: float, x_end: float, plunges: list[float], y_near: float, y_clear: float) -> list[str]:
    """One tooth space (mm): from the clear position, for each plunge a rapid
    to ``y_near`` (short of the tips), in by Y at the entry feed with the
    cutter's centre at ``x_start``, along X at the cutting feed to ``x_end``,
    back out to ``y_clear`` in a rapid."""
    lines = [f"G0 Y{y_clear:.4f}", f"G0 X{x_start:.4f} Z0.0000"]
    for y in plunges:
        lines += [
            f"G0 Y{y_near:.4f}",
            f"G1 Y{y:.4f} F{{plunge}}",
            f"G1 X{x_end:.4f} F{{feed}}",
            f"G0 Y{y_clear:.4f}",
            f"G0 X{x_start:.4f}",
        ]
    return lines[:-1]


def _flat(x1: float, x2: float, y: float, z: float, z_clear: float) -> list[str]:
    """The D-flat (mm): over the first pass's start beside the boss, down to
    ``z_clear``, fed to the flat's depth ``z`` in air, across to +``y``, over
    to the second pass's station in air, back across to -``y``, up."""
    return [
        f"G0 X{x1:.4f} Y{-y:.4f}",
        f"G0 Z{z_clear:.4f}",
        f"G1 Z{z:.4f} F{{plunge}}",
        f"G1 Y{y:.4f} F{{feed}}",
        f"G1 X{x2:.4f} F{{feed}}",
        f"G1 Y{-y:.4f} F{{feed}}",
        f"G0 Z{z_clear:.4f}",
    ]


def _in_per_min(name: str, feed: str) -> float:
    number, unit = feed.split(maxsplit=1)
    if unit != "in/min":
        raise ValueError(f"shop setting {name} feed {feed!r}: expected in/min")
    return float(number)


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    p = plan["parameters"]
    f = features["features"]
    tips = f["tips"]
    teeth = int(tips["teeth"])
    # The drawing's depth of cut below the nominal tips: the file aims at
    # its middle.
    depth_in = [float(v) / IN for v in tips["plunge"]]
    depth_mid_in = sum(depth_in) / 2
    od_in = float(tips["nominal_dia"]) / IN
    length_mm = float(f["nose_face"]["station_nominal"])
    length_in = length_mm / IN
    flat_in = float(f["flat"]["to_axis_nominal"]) / IN
    full_depth_min_in = float(tips["full_depth_min"]) / IN
    runout_max_in = float(tips["cutter_runout_max"]) / IN

    # The plan's printed numbers against the drawing's.
    for key, value in (
        ("plunge_in", depth_mid_in),
        ("x_rear_in", -length_in),
        ("od_nominal_in", od_in),
        ("flat_z_in", flat_in),
    ):
        if abs(p[key] - value) > PLAN_TOL_IN:
            raise ValueError(f"plan parameter {key} = {p[key]}: the drawing gives {value:.4f}")
    # The pass starts with the cutter's centre behind the part-off's face and
    # ends with the space full depth to the drawing's least length, its
    # run-out (the arc's rise over the boss) inside the drawing's most.
    if not p["x_start_in"] < p["x_part_in"] < p["x_rear_in"]:
        raise ValueError("the cutter's centre must start behind the part-off's face")
    if p["x_end_in"] - p["x_rear_in"] < full_depth_min_in:
        raise ValueError("the spaces stop short of the drawing's full-depth length")
    if p["x_end_in"] - p["x_rear_in"] + 0.057 > runout_max_in:
        raise ValueError("the cutter's run-out passes the drawing's most")
    # At the entry the cutter's far edge stands clear of the head's jaws.
    if p["x_start_in"] - p["cutter_dia_in"] / 2 <= -p["stick_out_in"]:
        raise ValueError("at the Y entry the cutter's far edge reaches the head's jaws")
    if not 0.0 < p["rough_plunge_in"] < p["plunge_in"]:
        raise ValueError("the rough plunge must lie between the outside and the finish plunge")
    if not p["y_index_in"] < p["y_clear_in"] < 0.0:
        raise ValueError("y_clear_in must stand short of the tips, y_index_in farther out")
    # The flat: the first pass's wall inside the drawing's end station, in
    # front of the step; the second pass's edge past the nose; both from air.
    wall_in = p["flat_x1_in"] - p["em_dia_in"] / 2
    station = [v / IN for v in f["flat"]["end_station"]]
    if not station[0] <= wall_in + length_in <= station[1]:
        raise ValueError(f"the flat's wall at {wall_in + length_in:.4f} from the rear face misses the drawing's end station")
    if wall_in <= -p["step_z_in"]:
        raise ValueError("the flat's wall reaches the step")
    if p["flat_x2_in"] + p["em_dia_in"] / 2 <= 0.0 or p["flat_x2_in"] - p["flat_x1_in"] >= p["em_dia_in"]:
        raise ValueError("the flat's second pass must reach past the nose and overlap the first")
    boss_r_in = float(f["boss"]["dia_ref"]) / IN / 2 + 0.0005
    if p["flat_y_in"] - p["em_dia_in"] / 2 <= boss_r_in:
        raise ValueError("the flat's passes must start and end clear of the boss")
    if p["flat_clear_z_in"] <= od_in / 2:
        raise ValueError("the flat's clear height must stand over the tips")

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    setting = shop["settings"][SETTING]
    rpm = float(setting["rpm"])
    if rpm != float(p["cutter_rpm"]):
        raise ValueError(f"plan cutter_rpm {p['cutter_rpm']} is not the shop setting's {rpm:g}")
    if _in_per_min(SETTING, setting["feed"]) != float(p["cutter_feed_in_min"]):
        raise ValueError(f"plan cutter_feed_in_min {p['cutter_feed_in_min']} is not the shop setting's {setting['feed']}")
    feed = float(p["cutter_feed_in_min"]) * IN
    plunge_feed = float(p["plunge_feed_in_min"]) * IN
    dia = float(p["cutter_dia_in"]) * IN

    em_tool = next(t for t in plan["tools"] if t["id"] == "endmill")
    em_setting = shop["settings"][FLAT_SETTING]
    em_rpm = float(em_setting["rpm"])
    em_feed = em_rpm * int(em_setting["flutes"]) * float(em_setting["chip_load_mm_per_tooth"])
    if em_rpm != float(p["em_rpm"]) or abs(em_feed / IN - float(p["em_feed_in_min"])) > 0.05:
        raise ValueError(f"plan em_rpm/em_feed_in_min are not the shop setting {FLAT_SETTING}'s")
    em_plunge = float(p["em_plunge_in_min"]) * IN
    em_dia = float(p["em_dia_in"]) * IN

    x_start, x_end = _mm(p["x_start_in"]), _mm(p["x_end_in"])
    plunges = [_mm(p["rough_plunge_in"]), _mm(p["plunge_in"])]
    teeth_lines = _space(x_start, x_end, plunges, _mm(p["y_clear_in"]), _mm(p["y_index_in"]))
    flat_z = _mm(p["flat_z_in"])
    flat_lines = _flat(_mm(p["flat_x1_in"]), _mm(p["flat_x2_in"]), _mm(p["flat_y_in"]), flat_z, _mm(p["flat_clear_z_in"]))

    # Model: the rear face at z = 0, the nose at z = length, the axis along
    # model z, the flat's normal model -y. Teeth: machine X = model z -
    # length (X0 the nose), Y = model y, Z = -model x (Z0 on the axis). Flat:
    # X the same, Y = -model x, Z = -model y (the flat on top).
    origin = [0.0, 0.0, length_mm]
    teeth_frame = {"origin": origin, "axes": [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]]}
    flat_frame = {"origin": origin, "axes": [[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]]}
    r = od_in * IN / 2 + STOCK_MARGIN_MM
    stock = ((-r, r), (-r, r), (-r, r))
    tips_top = _r(od_in * IN / 2)
    boss_top = _r(float(f["boss"]["dia_ref"]) / 2)
    flat_name, teeth_name = PROGRAMS[0][0], PROGRAMS[1][0]
    expect: list[list[Any]] = [
        [flat_name, "tool_changes", {"z_top": tips_top, "tools": [ENDMILL_NUMBER], "loads_first": True}],
        [flat_name, "spindle", {"rpm": [[em_rpm]]}],
        [flat_name, "pauses", {"z_top": tips_top, "count": 0}],
        [flat_name, "depth", {"z_min": _r(flat_z)}],
        [flat_name, "air_feed", {"z_top": boss_top}],
        [flat_name, "rapids_clear", {"z_top": tips_top}],
        [teeth_name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
        [teeth_name, "spindle", {"rpm": [[rpm]]}],
        [teeth_name, "pauses", {"z_top": 0.0, "count": 0}],
        # The cutter stays in its touched-off plane, the piece's stock on
        # both sides of it: no feed move runs above the stock.
        [teeth_name, "depth", {"z_min": 0.0}],
        [teeth_name, "air_feed", {"z_top": _r(float(p["space_width_mm"]) / 2)}],
        # Two passes along +X, the stock toward +Y on the cutter's left under
        # M3: conventional; the finish pass takes the rough's allowance.
        [
            teeth_name,
            "side_passes",
            {
                "axis": "Y",
                "final": _r(plunges[-1]),
                "raw": 0.0,
                "max_step": _r(plunges[0]),
                "finish": _r(plunges[1] - plunges[0]),
                "direction": 1.0,
                "span": _r((x_end - x_start) / 2),
                "below_z": 1.0,
                "cut": "conventional",
            },
        ],
    ]
    import _cam_fixtures

    _jaw_x = -p["stick_out_in"] * IN
    _tail_x = 0.75 * IN
    _r2 = p["cutter_dia_mm"] / 2
    _od = p["od_nominal_in"] * IN
    expect += [
        [
            "pd-transgear-feed-pinion-01-flat",
            "fixtures",
            {
                "tools": [_cam_fixtures.tool_stack(em_dia / 2, 30.0, holder=_cam_fixtures.HolderKind.R8)],
                "solids": _cam_fixtures.dividing_head_solids(
                    p["head_centre_height_mm"], _jaw_x, 0.0, tailstock_x=_tail_x
                ),
            },
        ],
        [
            "pd-transgear-feed-pinion-02-teeth",
            "fixtures",
            {
                "tools": [_cam_fixtures.tool_stack(_r2, p["arbor_nose_to_cutter_mm"], holder=_cam_fixtures.HolderKind.ARBOR)],
                "solids": _cam_fixtures.dividing_head_solids(
                    p["head_centre_height_mm"], _jaw_x, _r2 + _od / 2, tailstock_x=_tail_x
                ),
            },
        ],
    ]
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "teeth_frame": teeth_frame,
        "flat_frame": flat_frame,
        "stock": stock,
        "teeth": teeth,
        "tool": {"name": cutter_tool["name"], "number": 1, "dia": dia, "rpm": rpm, "feed": feed, "plunge": plunge_feed},
        "endmill": {"name": em_tool["name"], "number": ENDMILL_NUMBER, "dia": em_dia, "rpm": em_rpm, "feed": em_feed, "plunge": em_plunge},
        "teeth_lines": [WORK_OFFSETS["space"], *teeth_lines],
        "flat_lines": [WORK_OFFSETS["flat"], *flat_lines],
        "expect": expect,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for the posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. Two
    Jobs, one per frame; returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    ops = {}
    for key, label, frame, tool, lines in (
        ("flat", "feed pinion D-flat", ctx["flat_frame"], ctx["endmill"], ctx["flat_lines"]),
        ("space", "feed pinion teeth", ctx["teeth_frame"], ctx["tool"], ctx["teeth_lines"]),
    ):
        model = rt.import_step(doc, f"Sleeve {key}", ctx["step"], frame["origin"], frame["axes"])
        target = rt.job(doc, label, [model], ctx["stock"])
        tc = rt.tool_controller(
            doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
        )
        ops[key] = rt.custom(target, tc, label, lines)
    rt.generate(doc)
    return {"ops": ops}


# The teeth are cut with a form cutter on a dividing head into a turned
# piece; the as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the flat and the teeth are cut on a dividing head;"
    " the as-machined report has no indexed, turned piece to start from"
)

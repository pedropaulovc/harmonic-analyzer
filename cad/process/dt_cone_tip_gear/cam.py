"""FreeCAD CAM recipe for MHA-DT-37, the cone tip gear: one tooth space.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The leaves' width,
diameter, floor and the pivot's length come from the feature export; the
cut's X stations, the plunges, the clear position and the first run's
allowance from ``plan.toml`` ``[parameters]``; the cutter's speed and feed
from the shop (``shop/dt.toml`` ``settings.fly-cutter-dt6-c675``). The path
is written here (``rt.custom``): straight lines.

Route (``plan.toml``): the turned piece lies between the BS-0 dividing
head's 3-jaw (its bar end) and the head's tailstock centre (its tail stub),
level at the table's left end; the DT6-FORM1 fly cutter (bit MHA-DT-37-TL-01
in bar MHA-DT-37-TL-02) runs in the 3/8 R8 collet on the operator's side.
dt-cone-tip-gear-01-leaves cuts one tooth space and ends; the operator
indexes the head 4 notches of its direct plate and runs it again, 6 times.

Work frame (G55), set by the traveler's touch-offs: X0 the north face, +X
toward the tail (3D probe); Z0 the bit's axis, the form's centreline, on the
gear's axis (the bar's end on a leaf on the crest, plus the bit's height
over it); Y0 the bit's tip on the leaves' outside less the first run's
allowance, +Y into the work. The cutter never leaves Z0.

Toolpath rules (machining-dfm "Cutter plan"): the cutter turns M3 on the
operator's side, so its edge runs +X at the work and the feed is +X,
conventional, thrusting the piece toward the tailstock's centre. Each pass
enters by Y with the cutter's centre over the spigot, where its tip clears
the stem and the leaves, then feeds along X until its centre is past the
north face (the space full depth across the width) and stops short of where
the tip would reach the tail stub. A rough pass, then the finish pass.
"""

from __future__ import annotations

import math
from typing import Any

STEM = "dt_cone_tip_gear"
COMMENT = "MHA-DT-37 cone tip gear"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cone-tip-gear-01-leaves", ("space",)),
)
# The file runs on the fly cutter already in its collet and touched off on
# the work: the tool setter cannot measure it.
LOAD_FIRST_TOOL: tuple[str, ...] = ()
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("cutter",)
# Setup 3's zeros are off the vise (standing "A zero off the vise", owner
# 2026-12-19): the file runs in G55, its first line selects it.
WORK_OFFSETS = {"space": "G55"}
IN = 25.4
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_IN = 0.0001
# The stock box FreeCAD's Job wants round the model: this far past it.
STOCK_MARGIN_MM = 5.0
# What the bit's tip must clear: the spigot at the plunge, the leaves and the
# tail stub along the pass.
CLEAR_MIN_IN = 0.01


def _r(value: float) -> float:
    return round(value, 4)


def _mm(inches: float) -> float:
    """A plan inch number on the posted file's four-place inch grid, in mm."""
    return round(inches, 4) * IN


def _mid(band: list[float]) -> float:
    return (float(band[0]) + float(band[1])) / 2 / IN


def reach(swing_in: float, tip_r_in: float, surface_r_in: float) -> float:
    """Half the chord the cutter's swing cuts at ``surface_r_in`` from the
    gear's axis when its tip stands ``tip_r_in`` from it: how far along X from
    the cutter's centre its edge meets a surface of that radius."""
    inset = surface_r_in - tip_r_in
    return math.sqrt(max(swing_in**2 - (swing_in - inset) ** 2, 0.0))


def _space(x_start: float, x_end: float, plunges: list[float], y_near: float, y_clear: float) -> list[str]:
    """One tooth space (mm): from the clear position, for each plunge a rapid
    to ``y_near``, in by Y at the feed with the cutter's centre at ``x_start``
    (over the spigot, in air), along X at the feed to ``x_end``, back out to
    ``y_clear`` in a rapid."""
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


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    p = plan["parameters"]
    f = features["features"]
    tips = f["tips"]
    teeth = int(tips["teeth"])
    width_in = _mid(f["leaves_north"]["width"])
    pivot_in = _mid(f["leaves_north"]["pivot_length"])
    leaves_r = float(p["leaves_aim_in"]) / 2
    floor_mid = _mid(tips["root_dia"])
    stem_r = float(p["stem_aim_in"]) / 2

    # The plan's printed numbers against the drawing's.
    for key, value in (
        ("plunge_in", leaves_r - floor_mid / 2),
        ("z_south_in", p["z_north_in"] + width_in),
        ("z_north_in", p["z_pivot_end_in"] + pivot_in),
    ):
        if abs(p[key] - value) > PLAN_TOL_IN:
            raise ValueError(f"plan parameter {key} = {p[key]}: the drawing gives {value:.4f}")
    lo, hi = (float(v) / IN for v in tips["dia"])
    if not lo <= p["leaves_aim_in"] <= hi:
        raise ValueError(f"plan leaves_aim_in {p['leaves_aim_in']} is outside the drawing's {lo:.4f}-{hi:.4f}")
    swing = float(p["swing_in"])
    tip_r = leaves_r - p["plunge_in"]
    # The pass: in by Y over the spigot, clear of it and of the leaves; full
    # depth across the width; stopped short of the tail stub.
    if tip_r - stem_r < CLEAR_MIN_IN:
        raise ValueError("at the plunge the bit's tip does not clear the spigot")
    if p["x_start_in"] + reach(swing, tip_r, leaves_r) > -width_in - CLEAR_MIN_IN:
        raise ValueError("at x_start_in the cutter's edge reaches the leaves' south face")
    if not p["x_end_in"] > 0.0:
        raise ValueError("the cutter's centre must end past the north face")
    if p["x_end_in"] + reach(swing, tip_r, leaves_r) > pivot_in - CLEAR_MIN_IN:
        raise ValueError("at x_end_in the cutter's edge reaches the tail stub")
    if not (p["first_run_shallow_in"] < p["rough_plunge_in"] < p["plunge_in"]):
        raise ValueError("the rough plunge must lie between the touch and the finish plunge")
    if not p["y_index_in"] < p["y_clear_in"] < 0.0:
        raise ValueError("y_clear_in must stand short of the work, y_index_in farther out")

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    setting = shop["settings"]["fly-cutter-dt6-c675"]
    rpm = float(setting["rpm"])
    feed_in = float(setting["feed"].split()[0])
    if rpm != float(p["cutter_rpm"]):
        raise ValueError(f"plan cutter_rpm {p['cutter_rpm']} is not the shop setting's {rpm:g}")
    if abs(feed_in - float(p["cutter_feed_in_min"])) > 1e-9:
        raise ValueError(f"plan cutter_feed_in_min {p['cutter_feed_in_min']} is not the shop setting's {feed_in:g}")
    feed = feed_in * IN
    dia = 2 * swing * IN

    x_start, x_end = _mm(p["x_start_in"]), _mm(p["x_end_in"])
    y_clear = _mm(p["y_index_in"])
    y_touch = _mm(p["first_run_shallow_in"])
    plunges = [_mm(p["rough_plunge_in"]), _mm(p["plunge_in"])]
    lines = _space(x_start, x_end, plunges, _mm(p["y_clear_in"]), y_clear)

    # Machine +X is the model's +Z (the spigot at the head, the pivot at the
    # tail), +Y the model's −Y, +Z the model's +X; X0 the north face.
    north_mm = float(f["leaves_north"]["plane"]["value"])
    frame = {
        "origin": [0.0, 0.0, north_mm],
        "axes": [[0.0, 0.0, 1.0], [0.0, -1.0, 0.0], [1.0, 0.0, 0.0]],
    }
    r = float(tips["dia"][1]) / 2 + STOCK_MARGIN_MM
    spigot_end = float(f["spigot_end"]["plane"]["value"]) - north_mm
    pivot_end = float(f["pivot_end"]["plane"]["value"]) - north_mm
    stock = ((spigot_end - STOCK_MARGIN_MM, pivot_end + STOCK_MARGIN_MM), (-r, r), (-r, r))
    name = PROGRAMS[0][0]
    expect: list[list[Any]] = [
        [name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
        [name, "spindle", {"rpm": [[rpm]]}],
        [name, "pauses", {"z_top": 0.0, "count": 0}],
        # The cutter stays in its touched-off plane, the work on both sides of
        # it: no feed move runs above the stock.
        [name, "depth", {"z_min": 0.0}],
        [name, "air_feed", {"z_top": _r(float(p["space_width_mm"]) / 2)}],
        # Two passes along +X, the work toward +Y on the cutter's left under
        # M3: conventional; the finish pass takes the rough's allowance.
        [
            name,
            "side_passes",
            {
                "axis": "Y",
                "final": _r(plunges[-1]),
                "raw": _r(y_touch),
                "max_step": _r(plunges[0] - y_touch),
                "finish": _r(plunges[1] - plunges[0]),
                "direction": 1.0,
                "span": _r((x_end - x_start) / 2),
                "below_z": 1.0,
                "cut": "conventional",
            },
        ],
    ]
    import _cam_fixtures

    _r_cut = p["cutter_dia_mm"] / 2
    _od = features["features"]["tips"]["dia"][1] if "tips" in features["features"] else 10.0
    # head_out_in (1.75 in) is from the tail end; G54 X0 is the north face (z_north_in = 0.55 in inside tail end),
    # so the BS-0 jaw faces stand at -(head_out_in - z_north_in) and the tailstock centre meets the tail at +z_north_in.
    # The fly cutter runs in a 3/8 R8 collet at bar_out_mm.
    expect.append([
        PROGRAMS[0][0],
        "fixtures",
        {
            "tools": [_cam_fixtures.tool_stack(_r_cut, p["bar_out_mm"], holder=_cam_fixtures.HolderKind.R8)],
            "solids": _cam_fixtures.dividing_head_solids(
                p["head_centre_height_mm"],
                -(p["head_out_in"] - p["z_north_in"]) * IN,
                _r_cut + _od / 2,
                tailstock_x=p["z_north_in"] * IN,
            ),
        },
    ])
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frame": frame,
        "stock": stock,
        "teeth": teeth,
        "tool": {"name": cutter_tool["name"], "number": 1, "dia": dia, "rpm": rpm, "feed": feed, "plunge": feed},
        "lines": [WORK_OFFSETS["space"], *lines],
        "expect": expect,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for the posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job;
    returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    model = rt.import_step(doc, "Gear", ctx["step"], ctx["frame"]["origin"], ctx["frame"]["axes"])
    target = rt.job(doc, "cone tip gear leaves", [model], ctx["stock"])
    tool = ctx["tool"]
    tc = rt.tool_controller(
        doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
    )
    ops = {"space": rt.custom(target, tc, "tooth space", ctx["lines"])}
    rt.generate(doc)
    return {"ops": ops}


# The leaves are form-cut on a dividing head into a piece turned between
# centres; the as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the leaves are form-cut one space at a time on a dividing head;"
    " the as-machined report has no indexed, turned piece to start from"
)

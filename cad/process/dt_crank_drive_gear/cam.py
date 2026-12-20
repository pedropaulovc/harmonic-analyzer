"""FreeCAD CAM recipe for MHA-DT-07, the crank drive gear: one tooth space.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The gear's tooth
count, plunge and inclination come from the feature export (the tips'
requirement); the cut's X stations, the rough plunge, the clear position and
the first run's allowance from ``plan.toml`` ``[parameters]``; the cutter's
speed and feed from the shop (``shop/gears.toml``). The path is written here
(``rt.custom``): straight lines.

Route (``plan.toml``): the bored and broached blank sits on the keyed arbor
MHA-DT-03-TL-03 in the BS-0 dividing head's 3-jaw, the head tilted 12° nose
up at the table's left end; the 24DP #2 involute cutter runs on the 1 in R8
stub arbor in the spindle, on the operator's side of the blank.
dt-crank-drive-gear-01-teeth cuts one tooth space and ends; the operator
indexes the head one space and runs it again, 64 times.

Work frame (G55), each axis set by the traveler's touch-offs with the cutter
itself: X0 the chamfered face where the cutter's plane meets it, +X toward the
tail; Z0 the cutter's central plane where it crosses the gear's axis, .07
from the chamfered face (the drawing's crossing); Y0 the cutter's tooth tip on
the blank's outside less the first run's allowance, +Y into the blank. The
cutter never leaves Z0.

Toolpath rules (machining-dfm "Cutter plan"): the cutter turns M3 on the
operator's side, so its teeth run +X at the blank and the feed is +X,
conventional, thrusting the blank toward the arbor's collar and nut. The
kit's 1.26-1.30 standoff leaves no room to start clear of the blank behind
its parted face (the cutter's far edge would meet the jaws), so each pass
enters by Y, at the slower entry feed, with the cutter's centre just behind
the parted face, then feeds along X until its centre is past the chamfered face:
the space is full depth across the whole width. A rough pass, then the
finish pass at the drawing's plunge.
"""

from __future__ import annotations

import math
from typing import Any

STEM = "dt_crank_drive_gear"
COMMENT = "MHA-DT-07 crank drive gear"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-crank-drive-gear-01-teeth", ("space",)),
)
# The file runs on the gear cutter already on its arbor and touched off on
# the blank: the tool setter cannot measure it.
LOAD_FIRST_TOOL: tuple[str, ...] = ()
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("cutter",)
# Setup 4's zeros are off the vise (standing "A zero off the vise", owner
# 2026-12-19): the file runs in G55, its first line selects it.
WORK_OFFSETS = {"space": "G55"}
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
    to ``y_near`` (short of the blank), in by Y at the entry feed with the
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


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    p = plan["parameters"]
    tips = features["features"]["tips"]
    teeth = int(tips["teeth"])
    incline = math.radians(float(tips["inclination_nominal_deg"]))
    plunge_ref_in = float(tips["plunge_ref_mm"]) / IN
    crossing_in = float(tips["crossing_nominal_mm"]) / IN
    width_in = float(features["features"]["north_face"]["width_nominal"]) / IN

    # The plan's printed numbers against the drawing's.
    for key, value in (
        ("plunge_in", plunge_ref_in),
        ("x_cross_in", -crossing_in / math.cos(incline)),
        ("x_north_in", -width_in / math.cos(incline)),
    ):
        if abs(p[key] - value) > PLAN_TOL_IN:
            raise ValueError(f"plan parameter {key} = {p[key]}: the drawing gives {value:.4f}")
    if abs(p["tilt_deg"] - math.degrees(incline)) > 0.05:
        raise ValueError(f"plan tilt_deg {p['tilt_deg']}: the drawing's inclination is {math.degrees(incline):.4f}")
    # The pass is full depth across the width: the cutter's centre starts
    # behind the parted face and ends past the chamfered face.
    if not (p["x_start_in"] < p["x_north_in"] and p["x_end_in"] > 0.0):
        raise ValueError("the cutter's centre must start behind the parted face and end past the chamfered face")
    if not (p["first_run_shallow_in"] < p["rough_plunge_in"] < p["plunge_in"]):
        raise ValueError("the rough plunge must lie between the touch and the finish plunge")
    if abs(p["y_touch_set_in"] - (p["first_run_shallow_in"] - p["leaf_in"])) > PLAN_TOL_IN:
        raise ValueError("y_touch_set_in is not the first run's allowance less the leaf")
    if not p["y_index_in"] < p["y_clear_in"] < 0.0:
        raise ValueError("y_clear_in must stand short of the blank, y_index_in farther out")

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    setting = shop["settings"]["gear-cutter-24dp-1018"]
    rpm = float(setting["rpm"])
    feed = float(p["cutter_feed_in_min"]) * IN
    plunge_feed = float(p["plunge_feed_in_min"]) * IN
    if rpm != float(p["cutter_rpm"]):
        raise ValueError(f"plan cutter_rpm {p['cutter_rpm']} is not the shop setting's {rpm:g}")
    dia = float(p["cutter_dia_in"]) * IN

    x_start, x_end = _mm(p["x_start_in"]), _mm(p["x_end_in"])
    y_clear = _mm(p["y_index_in"])
    y_touch = _mm(p["first_run_shallow_in"])
    plunges = [_mm(p["rough_plunge_in"]), _mm(p["plunge_in"])]
    lines = _space(x_start, x_end, plunges, _mm(p["y_clear_in"]), y_clear)

    s, c = math.sin(incline), math.cos(incline)
    frame = {
        "origin": [0.0, 0.0, crossing_in * IN],
        "axes": [[-s, 0.0, -c], [0.0, 1.0, 0.0], [c, 0.0, -s]],
    }
    r = float(tips["dia"][1]) / 2 + STOCK_MARGIN_MM
    stock = ((-r, r), (-r, r), (-r, r))
    name = PROGRAMS[0][0]
    expect: list[list[Any]] = [
        [name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
        [name, "spindle", {"rpm": [[rpm]]}],
        [name, "pauses", {"z_top": 0.0, "count": 0}],
        # The cutter stays in its touched-off plane, the blank's stock on
        # both sides of it: no feed move runs above the stock.
        [name, "depth", {"z_min": 0.0}],
        [name, "air_feed", {"z_top": _r(float(p["space_width_mm"]) / 2)}],
        # Two passes along +X, the stock toward +Y on the cutter's left under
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
    _od = p["od_aim_in"] * IN
    # BS-0 jaw front face plane in G54 Z0: the parted face stands at x_north_in,
    # and the chuck jaw faces stand standoff_min_in (1.26 in) behind the arbor
    # shoulder along the 12-deg tilted axis (excluding arbor_grip_mm inside the chuck).
    _jaw_x = (p["x_north_in"] - p["standoff_min_in"] / math.cos(incline)) * IN
    expect.append([
        PROGRAMS[0][0],
        "fixtures",
        {
            "tools": [_cam_fixtures.tool_stack(_r_cut, p["arbor_nose_to_cutter_mm"], holder=_cam_fixtures.HolderKind.ARBOR)],
            "solids": _cam_fixtures.dividing_head_solids(
                p["head_centre_height_mm"], _jaw_x, _r_cut + _od / 2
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
        "tool": {"name": cutter_tool["name"], "number": 1, "dia": dia, "rpm": rpm, "feed": feed, "plunge": plunge_feed},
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
    target = rt.job(doc, "crank drive gear teeth", [model], ctx["stock"])
    tool = ctx["tool"]
    tc = rt.tool_controller(
        doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
    )
    ops = {"space": rt.custom(target, tc, "tooth space", ctx["lines"])}
    rt.generate(doc)
    return {"ops": ops}


# The teeth are cut with a form cutter on a tilted dividing head into a
# turned blank; the as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the teeth are form-cut one space at a time on a tilted dividing head;"
    " the as-machined report has no indexed, turned blank to start from"
)

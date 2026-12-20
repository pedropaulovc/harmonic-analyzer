"""FreeCAD CAM recipe for MHA-DT-01, the alignment pinion drum: one tooth space.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The tooth count, the
plunge and the drum's length come from the feature export (the tips' and
the front end's requirements); the cut's X stations, the rough plunge and the
clear position from ``plan.toml`` ``[parameters]``; the cutter's speed from
the shop (``shop/gears.toml``). The path is written here (``rt.custom``):
straight lines.

Route (``plan.toml``): the turned drum's stub in the BS-0 dividing head's
3-jaw, the head level at the table's left end, its tailstock centre in end
A's seat; the 48DP #4 involute cutter on the 7/8 stub arbor in the spindle,
on the operator's side. dt-alignment-pinion-01-teeth cuts one tooth space
and ends; the operator indexes the head one space and runs it again, 32
times.

Work frame (G55), set by the traveler's touch-offs: X0 end A, +X away from
the head; Z0 the cutter's central plane at the drum's axis; Y0 the cutter's
tooth tip .004 short of the drum's outside, +Y into the drum. The cutter
never leaves Z0.

Toolpath rules (shop/gears.toml conventions): the cutter turns M3 on the
operator's side, so the feed is +X, conventional. Each pass enters by Y with
the cutter's centre over the neck just behind the drum (the neck stands
inside the root, so the cutter runs onto air there), then feeds along X
until its centre is at end A: the space is full depth along the whole drum,
and the tailstock centre in end A stays inside the cutter's edge. A rough
pass, then the finish pass at the drawing's plunge.
"""

from __future__ import annotations

import math
from typing import Any

STEM = "dt_alignment_pinion"
COMMENT = "MHA-DT-01 alignment pinion drum"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-alignment-pinion-01-teeth", ("space",)),
)
# The file runs on the gear cutter already on its arbor and touched off on
# the drum: the tool setter cannot measure it.
LOAD_FIRST_TOOL: tuple[str, ...] = ()
# Setup 3's zeros are off the vise (standing "A zero off the vise", owner
# 2026-12-19): the file runs in G55, its first line selects it.
WORK_OFFSETS = {"space": "G55"}
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("cutter",)
IN = 25.4
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_IN = 0.0001
# The stock box FreeCAD's Job wants round the model: this far past it.
STOCK_MARGIN_MM = 5.0
# The cutter's edge stays this far from the head's jaws at its Y entry.
JAW_CLEARANCE_MIN_IN = 0.1
# The cutter's edge stays this far from the head's tailstock centre at end A
# (cad/config/shop-equipment/cnc.toml jaw_clearance_min_mm, 1 mm).
CENTRE_CLEARANCE_MIN_IN = 1.0 / IN


def _r(value: float) -> float:
    return round(value, 4)


def _mm(inches: float) -> float:
    """A plan inch number on the posted file's four-place inch grid, in mm."""
    return round(inches, 4) * IN


def _space(x_start: float, x_end: float, plunges: list[float], y_near: float, y_clear: float) -> list[str]:
    """One tooth space (mm): from the clear position, for each plunge a rapid
    to ``y_near`` (short of the drum), in by Y at the entry feed with the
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
    plunge_ref_in = float(tips["plunge_ref_mm"]) / IN
    drum_in = float(features["features"]["front_end"]["length_nominal"]) / IN

    # The plan's printed numbers against the drawing's.
    if abs(p["plunge_in"] - plunge_ref_in) > PLAN_TOL_IN:
        raise ValueError(f"plan parameter plunge_in = {p['plunge_in']}: the drawing gives {plunge_ref_in:.4f}")
    if abs(p["od_nominal_in"] - float(tips["nominal_dia"]) / IN) > PLAN_TOL_IN:
        raise ValueError("plan od_nominal_in is not the drawing's tip diameter")
    # The drum is turned .02 long for end B's facing; the cut runs its whole
    # length: the cutter's centre starts behind it, over the neck, and ends at
    # end A or past it.
    if not drum_in < p["drum_to_z_in"] <= drum_in + 0.03:
        raise ValueError(f"plan drum_to_z_in {p['drum_to_z_in']}: the drum is {drum_in:.3f} long plus end B's facing")
    if not (p["x_start_in"] < -p["drum_to_z_in"] and p["x_end_in"] >= 0.0):
        raise ValueError("the cutter's centre must start behind the drum and end at end A or past it")
    # The head's tailstock centre in end A's seat: at Op 20's band top
    # (centre_seat_dia_max_in), its 60° cone stands r_seat + tan 30° (X - x_end)
    # off the axis past end A. The cutter's edge at its deepest (the span at the
    # drawing's low limit, the tips at theirs) comes closest along the cone's
    # normal where X - x_end = R sin 30°; the normal clearance is radial_gap * cos 30°.
    if p["centre_seat_dia_in"] > p["centre_seat_dia_max_in"]:
        raise ValueError("plan centre_seat_dia_in exceeds centre_seat_dia_max_in")
    span_lo, span_hi = (float(v) / IN for v in tips["span"])
    # The span over k teeth moves 2 sin(k pi / z) per unit of plunge (the
    # stock-form cutter, dt_alignment_pinion_spec); Op 170's gain is its
    # inverse.
    sensitivity = 2.0 * math.sin(math.pi * int(tips["span_teeth"]) / teeth)
    if abs(p["span_gain"] - 1.0 / sensitivity) > 0.005:
        raise ValueError(f"plan span_gain {p['span_gain']} is not 1 / {sensitivity:.4f}")
    deepest_in = p["plunge_in"] + (span_hi - span_lo) / sensitivity
    axis_off_in = float(tips["dia"][0]) / IN / 2 - deepest_in + p["cutter_dia_in"] / 2
    half_angle = math.radians(30.0)
    radial_gap_in = (
        axis_off_in - p["centre_seat_dia_max_in"] / 2 - math.hypot(1.0, math.tan(half_angle)) * p["cutter_dia_in"] / 2
        - math.tan(half_angle) * p["x_end_in"]
    )
    centre_gap_in = radial_gap_in * math.cos(half_angle)
    if p["x_end_in"] > 0.0 or centre_gap_in < CENTRE_CLEARANCE_MIN_IN:
        raise ValueError(f"the cutter's edge comes {centre_gap_in:.4f} in normal from the tailstock centre's cone in end A")
    root_r_in = p["od_nominal_in"] / 2 - p["plunge_in"]
    if p["neck_dia_in"] / 2 > root_r_in - 0.005:
        raise ValueError("the neck stands proud of the root: the cutter would cut it")
    jaw_in = -p["s2_out_in"]
    if p["x_start_in"] - p["cutter_dia_in"] / 2 < jaw_in + JAW_CLEARANCE_MIN_IN:
        raise ValueError("the cutter's edge at its Y entry runs into the head's jaws")
    if -p["neck_to_z_in"] < jaw_in:
        raise ValueError("the neck runs into the jaws")
    if not (0.0 < p["rough_plunge_in"] < p["plunge_in"]):
        raise ValueError("the rough plunge must lie between the touch and the finish plunge")
    if not p["y_index_in"] < p["y_clear_in"] < 0.0:
        raise ValueError("y_clear_in must stand short of the drum, y_index_in farther out")

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    setting = shop["settings"]["gear-cutter-48dp-c360"]
    rpm = float(setting["rpm"])
    if rpm != float(p["cutter_rpm"]):
        raise ValueError(f"plan cutter_rpm {p['cutter_rpm']} is not the shop setting's {rpm:g}")
    if setting["feed"] != f"{p['cutter_feed_in_min']:.1f} in/min":
        raise ValueError(f"plan cutter_feed_in_min {p['cutter_feed_in_min']} is not the shop setting's {setting['feed']}")
    feed = float(p["cutter_feed_in_min"]) * IN
    plunge_feed = float(p["plunge_feed_in_min"]) * IN
    dia = float(p["cutter_dia_in"]) * IN

    x_start, x_end = _mm(p["x_start_in"]), _mm(p["x_end_in"])
    y_clear = _mm(p["y_index_in"])
    plunges = [_mm(p["rough_plunge_in"]), _mm(p["plunge_in"])]
    lines = _space(x_start, x_end, plunges, _mm(p["y_clear_in"]), y_clear)

    # Model: axis +Z, z = 0 end A (the drawing's back end), the drum toward
    # +z. Machine: X0 end A, the drum toward -X (the head), +Y into the drum
    # from the operator's side, Z up.
    frame = {"origin": [0.0, 0.0, 0.0], "axes": [[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]]}
    r = float(tips["dia"][1]) / 2 + STOCK_MARGIN_MM
    stock = ((-drum_in * IN - STOCK_MARGIN_MM, STOCK_MARGIN_MM), (-r, r), (-r, r))
    name = PROGRAMS[0][0]
    expect: list[list[Any]] = [
        [name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
        [name, "spindle", {"rpm": [[rpm]]}],
        [name, "pauses", {"z_top": 0.0, "count": 0}],
        # The cutter stays in its touched-off plane, the drum on both sides
        # of it: no feed move runs above the stock.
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

    _r_cut = p["cutter_dia_mm"] / 2
    _od = features["features"]["tips"]["dia"][1]
    expect.append([
        PROGRAMS[0][0],
        "fixtures",
        {
            "tools": [_cam_fixtures.tool_stack(_r_cut, p["arbor_nose_to_cutter_mm"], holder=_cam_fixtures.HolderKind.ARBOR)],
            "solids": _cam_fixtures.dividing_head_solids(
                p["head_centre_height_mm"],
                -p["s2_out_in"] * IN,
                _r_cut + _od / 2,
                tailstock_x=p["tailstock_standout_min_in"] * IN,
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
    model = rt.import_step(doc, "Drum", ctx["step"], ctx["frame"]["origin"], ctx["frame"]["axes"])
    target = rt.job(doc, "alignment pinion teeth", [model], ctx["stock"])
    tool = ctx["tool"]
    tc = rt.tool_controller(
        doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
    )
    ops = {"space": rt.custom(target, tc, "tooth space", ctx["lines"])}
    rt.generate(doc)
    return {"ops": ops}


# The teeth are cut with a form cutter on a dividing head into a turned
# drum; the as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the teeth are form-cut one space at a time on a dividing head;"
    " the as-machined report has no indexed, turned piece to start from"
)

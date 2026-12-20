"""FreeCAD CAM recipe for MHA-PD-06, the reducer disc: one tooth space.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The disc's tooth
count, plunge, outside and thickness come from the feature export (the tips'
and rear face's requirements); the cut's X stations, the rough plunge and
the clear positions from ``plan.toml`` ``[parameters]``; the cutter's speed
and feed from the shop (the gear-cutting row for 48DP in C36000). The path
is written here (``rt.custom``): straight lines.

Route (``plan.toml``): the bored and turned blank sits between two Ø3.00
backing discs on the shop-made cutting arbor, whose body is in the BS-0
dividing head's 3-jaw, level at the table's left end, with the head's
tailstock centre in the arbor's end; the 48DP #1 involute cutter runs on
the 7/8 stub arbor in the spindle, on the operator's side of the blank.
pd-rack-pinion-01-teeth cuts one tooth space and ends; the operator indexes
the head one space and runs it again, 150 times.

Work frame (G55), each axis set by the traveler's touch-offs: X0 the
blank's rear face (by the 3D probe, through the outer backing disc), +X
toward the tail; Z0 the cutter's central plane on the head's axis (the
cutter itself, from a 1-2-3 block whose height to the arbor's crest the
probe read); Y0 the cutter's tooth tip on the drawing's outside diameter
(the cutter itself on the turned outside, the measured diameter allowed
for), +Y into the blank. The cutter never leaves Z0.

Toolpath rules (machining-dfm "Cutter plan"): the cutter turns M3 on the
operator's side, so its teeth run +X at the blank and the feed is +X,
conventional, thrusting the blank toward the outer backing disc, the washer
and the nut. Each pass enters by Y, at the slower entry feed, with the
cutter's centre just behind the front face (the cutter's far edge then
stands clear of the head's jaws), then feeds along X until its centre is
past the rear face: the space is full depth across the whole thickness. A
rough pass, then the finish pass at the drawing's plunge.
"""

from __future__ import annotations

from typing import Any

STEM = "pd_rack_pinion"
COMMENT = "MHA-PD-06 reducer disc"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("pd-rack-pinion-01-teeth", ("space",)),
)
# The file runs on the gear cutter already on its arbor and touched off:
# the tool setter cannot measure it.
LOAD_FIRST_TOOL: tuple[str, ...] = ()
# Setup 3's zeros are off the vise (standing "A zero off the vise", owner
# 2026-12-19): the file runs in G55, its first line selects it.
WORK_OFFSETS = {"space": "G55"}
# Rule T-grip (cad/config/shop-equipment cnc.toml cnc.vise-grip): cam:pd_rack_pinion
# fails on a vise setup off the parallels the rule picks.
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("cutter",)
SETTING = "gear-cutter-48dp-c360"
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


def _in_per_min(feed: str) -> float:
    number, unit = feed.split(maxsplit=1)
    if unit != "in/min":
        raise ValueError(f"shop setting {SETTING} feed {feed!r}: expected in/min")
    return float(number)


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    p = plan["parameters"]
    tips = features["features"]["tips"]
    teeth = int(tips["teeth"])
    # The drawing's depth of cut below the nominal tips: the file aims at
    # its middle.
    depth_in = [float(v) / IN for v in tips["plunge"]]
    depth_mid_in = sum(depth_in) / 2
    od_in = float(tips["nominal_dia"]) / IN
    width_mm = float(features["features"]["rear_face"]["width_nominal"])
    width_in = width_mm / IN

    # The plan's printed numbers against the drawing's.
    for key, value in (
        ("plunge_in", depth_mid_in),
        ("x_front_in", -width_in),
        ("od_nominal_in", od_in),
    ):
        if abs(p[key] - value) > PLAN_TOL_IN:
            raise ValueError(f"plan parameter {key} = {p[key]}: the drawing gives {value:.4f}")
    # The pass is full depth across the thickness: the cutter's centre starts
    # behind the front face and ends past the rear face.
    if not (p["x_start_in"] < p["x_front_in"] and p["x_end_in"] > 0.0):
        raise ValueError("the cutter's centre must start behind the front face and end past the rear face")
    # At the entry the cutter's far edge stands clear of the head's jaws (the
    # arbor's shoulder at its least standoff behind the inner backing disc).
    jaws_in = p["x_front_in"] - p["disc_thickness_in"] - p["standoff_min_in"]
    if p["x_start_in"] - p["cutter_dia_in"] / 2 <= jaws_in:
        raise ValueError("at the Y entry the cutter's far edge reaches the head's jaws")
    # The finished roots stand outside the backing discs.
    if p["od_nominal_in"] / 2 - p["plunge_in"] <= p["disc_dia_in"] / 2:
        raise ValueError("the cutter would reach the backing discs")
    if not 0.0 < p["rough_plunge_in"] < p["plunge_in"]:
        raise ValueError("the rough plunge must lie between the outside and the finish plunge")
    if not p["y_index_in"] < p["y_clear_in"] < 0.0:
        raise ValueError("y_clear_in must stand short of the blank, y_index_in farther out")

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    setting = shop["settings"][SETTING]
    rpm = float(setting["rpm"])
    if rpm != float(p["cutter_rpm"]):
        raise ValueError(f"plan cutter_rpm {p['cutter_rpm']} is not the shop setting's {rpm:g}")
    if _in_per_min(setting["feed"]) != float(p["cutter_feed_in_min"]):
        raise ValueError(f"plan cutter_feed_in_min {p['cutter_feed_in_min']} is not the shop setting's {setting['feed']}")
    feed = float(p["cutter_feed_in_min"]) * IN
    plunge_feed = float(p["plunge_feed_in_min"]) * IN
    dia = float(p["cutter_dia_in"]) * IN

    x_start, x_end = _mm(p["x_start_in"]), _mm(p["x_end_in"])
    plunges = [_mm(p["rough_plunge_in"]), _mm(p["plunge_in"])]
    lines = _space(x_start, x_end, plunges, _mm(p["y_clear_in"]), _mm(p["y_index_in"]))

    # Model: the front face at z = 0, the rear face at z = width, the axis
    # along model z. Machine X = model z - width (X0 the rear face), Y = model
    # y, Z = -model x (Z0 on the axis).
    frame = {
        "origin": [0.0, 0.0, width_mm],
        "axes": [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]],
    }
    r = float(tips["nominal_dia"]) / 2 + STOCK_MARGIN_MM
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
    _od = p["od_nominal_in"] * IN
    expect.append([
        PROGRAMS[0][0],
        "fixtures",
        {
            "tools": [_cam_fixtures.tool_stack(_r_cut, p["arbor_nose_to_cutter_mm"], holder=_cam_fixtures.HolderKind.ARBOR)],
            "solids": _cam_fixtures.dividing_head_solids(
                p["head_centre_height_mm"],
                -p["blank_station_mm"],
                _r_cut + _od / 2,
                tailstock_x=p["arbor_span_mm"] - p["blank_station_mm"] + IN,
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
    model = rt.import_step(doc, "Disc", ctx["step"], ctx["frame"]["origin"], ctx["frame"]["axes"])
    target = rt.job(doc, "reducer disc teeth", [model], ctx["stock"])
    tool = ctx["tool"]
    tc = rt.tool_controller(
        doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
    )
    ops = {"space": rt.custom(target, tc, "tooth space", ctx["lines"])}
    rt.generate(doc)
    return {"ops": ops}


# The teeth are cut with a form cutter on a dividing head into a turned
# blank; the as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the teeth are form-cut one space at a time on a dividing head;"
    " the as-machined report has no indexed, turned blank to start from"
)

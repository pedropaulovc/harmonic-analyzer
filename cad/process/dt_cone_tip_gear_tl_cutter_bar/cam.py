"""FreeCAD CAM recipe for MHA-DT-37-TL-02, the fly-cutter bar: its cross hole.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The bar's diameter and
length, the cross hole's diameter band, its station from the cutting end and
its axis come from the feature export; the parallel, the overhang, the spot,
the pecks, the speeds and the drill's run past the bar from ``plan.toml``
``[parameters]`` and ``milling_cuts``; the #30's diameter from ``shop/``.
Every path is written here (``rt.custom``). Typed here, because neither
record carries them: the #2 centre drill's catalogue geometry (it sets the
spot depth), the twist drill's 118° point, the safe and clearance heights and
the vise jaws' depth (keep-out shapes only).

Route (``plan.toml``): the faced bar lies along the vise jaws on one 1 in
parallel standing on edge, the cutting end .75 in out past the jaws' left
face. dt-cone-tip-gear-tl-cutter-bar-01-cross-hole spots the hole with the #2
centre drill and pecks the #30 through, in the overhang, into air.

Work frame (G54): X0 the cutting end, +X along the bar toward the collet end;
Y0 the bar's axis, +Y toward the fixed jaw; Z0 the bar's top.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "dt_cone_tip_gear_tl_cutter_bar"
COMMENT = "MHA-DT-37-TL-02 fly-cutter bar"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cone-tip-gear-tl-cutter-bar-01-cross-hole", (("cross_spot",), ("cross_drill",))),
)
# The program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = ("dt-cone-tip-gear-tl-cutter-bar-01-cross-hole",)
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the files are not).
CAM_TOOLS = ("spot", "drill-30")
IN = 25.4
# ANSI #2 combined drill and countersink, 60° included (shop jig-spot names
# the size, not its geometry; as dt_pinion_arbor's recipe).
CENTRE_DRILL = {
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "body_mm": 3 / 16 * IN,
    "point_deg": 60.0,
}
# Jobber drills' point (the shop record gives the diameter only).
DRILL_POINT_DEG = 118.0
# Drill R planes start this far above the bar's top: real G0 brings the tool
# down to it, beside the jaws.
SAFE_MM = 1.0
# Moves to and from the hole run this far above the jaw tops; each tool
# projects at least the jaw tops plus its depth plus this from the chuck.
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the gripped bar.
JAW_DEPTH_MM = IN
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
HOLE = "cross_hole"


def _plan_operations(plan: dict[str, Any]):
    for setup in plan["setups"]:
        yield from setup.get("operations", ())


def _op_with_cut(
    plan: dict[str, Any], name: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    for op in _plan_operations(plan):
        for cut in op.get("milling_cuts", ()):
            if cut["name"] == name:
                return op, cut
    raise KeyError(f"plan has no milling cut {name!r}")


def _resolve(plan: dict[str, Any], value: Any, what: str) -> float:
    """A number, or a ``{{process.<parameter>}}`` binding read from [parameters]."""
    if isinstance(value, str):
        match = re.fullmatch(r"\{\{process\.(\w+)\}\}", value.strip())
        if not match:
            raise ValueError(
                f"{what} = {value!r}: only numbers and {{{{process.…}}}} bindings are read"
            )
        value = plan["parameters"][match.group(1)]
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    """Field ``key`` of the plan's milling cut ``name``."""
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _speed(plan: dict[str, Any], cut: str) -> tuple[float, float]:
    """(rpm, mm/min) the plan authors on the cut; its operation sets the same
    rpm by hand."""
    op, _record = _op_with_cut(plan, cut)
    rpm, feed = _cut(plan, cut, "rpm"), _cut(plan, cut, "feed_mm_min")
    if float(op["rpm"]) != rpm:
        raise ValueError(f"'{cut}': its operation's rpm is not the cut's {rpm:g}")
    return rpm, feed


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth below the bar's top at which the #2 centre drill's 60°
    countersink reaches ``dia``; refused unless it is between the pilot and
    the body."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(
            f"spot Ø{dia:.3f} is not between the pilot Ø{pilot:.3f} and the body Ø{body:.3f}"
        )
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _spot(xy: list[float], z: float, clear: float) -> list[str]:
    clear, r_plane = _r(clear), _r(SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G0 Z{r_plane:.3f}",
        f"G0 Z{clear:.3f}",
    ]


def _pecked(xy: list[float], tip: float, peck: float, clear: float) -> list[str]:
    """Drill from the bar's top to ``tip`` in pecks of ``peck``, each with a
    full retract to the R plane and a rapid back to just above the last peck.
    Moves to and from the hole run at ``clear``."""
    clear, r_plane = _r(clear), _r(SAFE_MM)
    depths = []
    depth = 0.0
    while depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(_r(depth))
    depths.append(_r(tip))
    lines = [f"G0 Z{clear:.3f}", f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}", f"G0 Z{r_plane:.3f}"]
    previous = None
    for z in depths:
        if previous is not None:
            lines += [f"G0 Z{r_plane:.3f}", f"G0 Z{_r(previous + PECK_REENTRY_MM):.3f}"]
        lines.append(f"G1 Z{z:.3f} F{{feed}}")
        previous = z
    return lines + [f"G0 Z{r_plane:.3f}", f"G0 Z{clear:.3f}"]


def _frame(
    origin: list[float], y_axis: list[float], z_axis: list[float]
) -> dict[str, Any]:
    """A right-handed setup frame from its Y and Z model axes: X = Y × Z."""
    y, z = y_axis, z_axis
    x = [
        y[1] * z[2] - y[2] * z[1],
        y[2] * z[0] - y[0] * z[2],
        y[0] * z[1] - y[1] * z[0],
    ]
    return {"origin": origin, "axes": [x, y, z]}


def _to(frame: dict[str, Any], p: list[float]) -> list[float]:
    """Model point ``p`` in the setup frame."""
    d = [p[i] - frame["origin"][i] for i in range(3)]
    return [sum(axis[i] * d[i] for i in range(3)) for axis in frame["axes"]]


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The bar and its cross hole from the export, in the model frame: the
    bar's axis along model +Y from the cutting end's plane at Y0, the hole
    along model X entering at the bar's +X side."""
    f = features["features"]
    bar, hole = f["bar"], f[HOLE]
    if bar["axis"] != [0.0, 1.0, 0.0] or bar["at"] != [0.0, 0.0, 0.0]:
        raise ValueError("bar: expected the model +Y axis from the origin")
    if f["cutting_end"]["plane"] != {"frame": "model", "axis": "y", "value": 0.0}:
        raise ValueError("cutting_end: expected the model Y0 plane")
    length = bar["length_nominal"]
    if not math.isclose(f["collet_end"]["plane"]["value"], length, abs_tol=1e-6):
        raise ValueError("collet_end: not at the bar's length from the cutting end")
    if hole["station_from"] != "cutting_end" or "thru" not in hole["requirements"]:
        raise ValueError(f"{HOLE}: expected a through hole stationed from the cutting end")
    radius = bar["dia_ref"] / 2
    if hole["axis"] != [-1.0, 0.0, 0.0] or hole["at"][2] != 0.0:
        raise ValueError(f"{HOLE}: expected a cross hole along model -X, on the axis")
    if not math.isclose(hole["at"][0], radius, abs_tol=1e-6):
        raise ValueError(f"{HOLE}: 'at' is not on the bar's surface")
    station = hole["at"][1]
    if not math.isclose(station, hole["station_nominal"], abs_tol=1e-6):
        raise ValueError(f"{HOLE}: 'at' is not its station from the cutting end")
    return {
        "length": length,
        "dia": bar["dia_ref"],
        "station": station,
        "station_max": hole["station"][1],
        "hole_dia": hole["dia"],
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]
    dia, length = g["dia"], g["length"]
    radius = dia / 2
    if not math.isclose(p["bar_dia_mm"], dia, abs_tol=1e-6):
        raise ValueError("process.bar_dia_mm is not the export's bar")

    d30 = _shop_tool(plan, shop, "drill-30")["diameter_mm"]
    if not g["hole_dia"][0] <= d30 <= g["hole_dia"][1]:
        raise ValueError(f"#30 Ø{d30} is outside the hole's band {g['hole_dia']}")
    _agree(plan, "drill_30_dia_mm", d30)
    if not math.isclose(_cut(plan, "cross drill", "cutter_dia_mm"), d30, abs_tol=1e-3):
        raise ValueError("'cross drill' cutter_dia_mm is not the #30's")

    # The bar on one parallel on edge: the jaw tops above Z0 (the bar's top)
    # by the jaw height less the parallel and the bar; the parallel narrower
    # than the bar, so the jaws close on the bar.
    jaw_top = p["vise_jaw_height_mm"] - p["riser_height_mm"] - dia
    _agree(plan, "jaw_top_over_bar_mm", jaw_top)
    if jaw_top < 0:
        raise ValueError("the bar stands above the jaw tops: the jaws would not grip it")
    if p["parallel_thickness_mm"] >= dia:
        raise ValueError("the parallel is as wide as the bar: the jaws would close on it")
    overhang = p["end_overhang_mm"]
    if overhang >= length:
        raise ValueError("the cutting end's overhang leaves nothing in the jaws")
    _agree(plan, "clamp_end_mm", overhang + p["vise_jaw_width_mm"])
    # The spacer on the parallel's right end (its left end flush with the
    # jaws' left face): inside the jaws, so they grip it, and clear of the bar.
    if p["parallel_length_mm"] > p["vise_jaw_width_mm"]:
        raise ValueError("the parallel runs out past the jaws: the spacer on its end is not gripped")
    if p["parallel_length_mm"] - p["spacer_length_mm"] < length - overhang:
        raise ValueError("the spacer on the parallel's right end runs into the bar")

    spot_dia = p["spot_dia_mm"]
    if not math.isclose(_cut(plan, "cross spot", "cutter_dia_mm"), spot_dia, abs_tol=1e-6):
        raise ValueError("'cross spot' cutter_dia_mm is not process.spot_dia_mm")
    if not d30 < spot_dia <= CENTRE_DRILL["body_mm"]:
        raise ValueError("the spot is not between the #30 and the centre drill's body")
    spot_depth = _spot_depth(spot_dia)
    tip = -(dia + p["drill_past_mm"] + _point(d30))
    _agree(plan, "drill_tip_mm", tip)
    peck = p["drill_peck_mm"]
    op = _op_with_cut(plan, "cross drill")[0]
    if op["peck"] != {"step_mm": "{{process.drill_peck_mm}}", "retract": "full"}:
        raise ValueError("'cross drill' peck is not process.drill_peck_mm with full retract")
    if peck > d30 / 2:
        raise ValueError("process.drill_peck_mm is over half the #30's diameter")

    # The hole drills in the overhang: the centre drill's body and the drill,
    # at the station's far limit, clear the jaws' and the parallel's left
    # side; each tool reaches its depth with the drill chuck above the jaw tops.
    if g["station_max"] + CENTRE_DRILL["body_mm"] / 2 >= overhang:
        raise ValueError("the hole is not in the overhang: the tools reach the jaws")
    if p["spot_projection_min_mm"] < jaw_top + spot_depth + CLEAR_MM:
        raise ValueError("spot_projection_min_mm: the chuck would reach the jaw tops")
    if p["drill_projection_min_mm"] < jaw_top - tip + CLEAR_MM:
        raise ValueError("drill_projection_min_mm: the chuck would reach the jaw tops")
    for key, oal in (("spot", "centre_drill_oal_mm"), ("drill", "drill_30_oal_mm")):
        if p[f"{key}_projection_min_mm"] >= p[oal]:
            raise ValueError(f"{key}_projection_min_mm: longer than the tool")

    speeds = {name: _speed(plan, name) for name in ("cross spot", "cross drill")}
    for name, key in (("cross spot", "spot"), ("cross drill", "drill")):
        if speeds[name] != (p[f"{key}_rpm"], p[f"{key}_feed_per_min_mm"]):
            raise ValueError(f"'{name}': not process.{key}_rpm and its feed")
    names = {tool["id"]: tool["name"] for tool in plan["tools"]}
    numbers = {
        tool["id"]: n
        for n, tool in enumerate((x for x in plan["tools"] if x["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # Frame (model point -> axes · (p - origin)): X along the bar from the
    # cutting end (model +Y), Z up the hole's axis (model +X), origin the
    # bar's top over its axis in the cutting end's plane.
    frame = _frame([radius, 0.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0])
    x, y, z = _to(frame, [radius, g["station"], 0.0])
    if not (
        math.isclose(x, g["station"], abs_tol=1e-6)
        and math.isclose(y, 0.0, abs_tol=1e-9)
        and math.isclose(z, 0.0, abs_tol=1e-9)
    ):
        raise ValueError("the frame does not put the hole on the axis at the bar's top")
    hole = [_r(x), _r(y)]
    stock = ((0.0, length), (-radius, radius), (-dia, 0.0))
    clear = jaw_top + CLEAR_MM

    jobs = [
        {
            "tool": "spot",
            "dia": CENTRE_DRILL["body_mm"],
            "shape": "drill",
            "tip_angle": CENTRE_DRILL["point_deg"],
            "rpm": speeds["cross spot"][0],
            "feed": speeds["cross spot"][1],
            "plunge": speeds["cross spot"][1],
            "label": "cross spot",
            "ops": [["cross_spot", "spot the cross hole", _spot(hole, -spot_depth, clear)]],
        },
        {
            "tool": "drill-30",
            "dia": d30,
            "shape": "drill",
            "tip_angle": DRILL_POINT_DEG,
            "rpm": speeds["cross drill"][0],
            "feed": speeds["cross drill"][1],
            "plunge": speeds["cross drill"][1],
            "label": "cross drill",
            "ops": [
                [
                    "cross_drill",
                    "peck the #30 cross hole through",
                    _pecked(hole, tip, peck, clear),
                ]
            ],
        },
    ]

    # Keep-outs: the jaws from the overhang on (to their tops), the parallel
    # under the bar from the jaws' left face (to its top, the bar's
    # underside).
    jaw_x = (overhang, overhang + p["vise_jaw_width_mm"])
    parallel_x = (overhang, overhang + p["parallel_length_mm"])
    half = p["parallel_thickness_mm"] / 2
    boxes = [
        _box("moving jaw", jaw_x, (-radius - JAW_DEPTH_MM, -radius), jaw_top),
        _box("fixed jaw", jaw_x, (radius, radius + JAW_DEPTH_MM), jaw_top),
        _box("parallel", parallel_x, (-half, half), -dia),
    ]
    name = PROGRAMS[0][0]
    tn = numbers

    def hole_checks(bottom: float, cutter: float) -> list[list[Any]]:
        return [
            ["holes", {"centres": [hole], "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": 0.0, "open_holes": [hole]}],
            ["vertical_below_top", {"z_top": 0.0}],
            ["air_feed", {"z_top": 0.0}],
            ["keep_out", {"radius": cutter / 2, "boxes": boxes}],
        ]

    expect: list[list[Any]] = [
        [
            name,
            "tool_changes",
            {"z_top": jaw_top, "tools": [tn["spot"], tn["drill-30"]], "loads_first": True},
        ],
        [name, "spindle", {"rpm": [[speeds["cross spot"][0]], [speeds["cross drill"][0]]]}],
        [name, "pauses", {"z_top": jaw_top, "count": 0}],
        [name, "depth", {"z_min": _r(tip)}],
    ]
    for k, checks in enumerate(
        (hole_checks(-spot_depth, CENTRE_DRILL["body_mm"]), hole_checks(tip, d30))
    ):
        expect += [[f"{name}@{k}", check, kwargs] for check, kwargs in checks]

    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
    )
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frames": {"hole": frame},
        "stock": stock,
        "names": names,
        "numbers": numbers,
        "jobs": jobs,
        "manual": {},
        "expect": expect,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    frame = ctx["frames"]["hole"]
    model = rt.import_step(doc, "Bar", ctx["step"], frame["origin"], frame["axes"])
    ops: dict[str, Any] = {}
    for section in ctx["jobs"]:
        target = rt.job(doc, section["label"], [model], ctx["stock"])
        tc = rt.tool_controller(
            doc,
            ctx["names"][section["tool"]],
            ctx["numbers"][section["tool"]],
            section["shape"],
            section["dia"],
            section["rpm"],
            section["feed"],
            section["plunge"],
            tip_angle=section.get("tip_angle"),
        )
        for key, label, lines in section["ops"]:
            ops[key] = rt.custom(target, tc, label, lines)
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}

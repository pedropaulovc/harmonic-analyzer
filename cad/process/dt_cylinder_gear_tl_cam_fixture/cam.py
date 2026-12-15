"""FreeCAD CAM recipe for MHA-DT-12-TL-01, the cylinder gears' cam turning fixture body.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The body's sizes come
from the feature export (the register, the thickness, the stub hole's station
and the clock-pin hole's stations and depth band); the parallels, the spots,
the runs past the back face, the reamer stations and the feeds from
``plan.toml`` ``[parameters]`` and ``milling_cuts``; the drills' and reamers'
diameters and the speeds from the shop (``shop/``). Every path is written
here (``rt.custom``): straight lines a recipe can state exactly. Typed here,
because no record carries them: the #2 centre drill's catalogue geometry (it
sets the spot depths), the twist drills' 118° point, the approach, safe and
clearance heights and the vise jaws' depth (keep-out shapes only).

Route (plan text in ``plan.toml``): the body is faced and turned on the
lathe in two chuckings (no NC). It then lies back face down on a 1 in
parallel along each jaw, gripped across the register, its front face over
the jaw tops: dt-cylinder-gear-tl-cam-fixture-01-holes spots both holes,
drills 23/64 and reams the .3740 stub hole through into the gap between the
parallels, then drills #53 and reams the .0615 clock-pin hole blind.
dt-cylinder-gear-tl-cam-fixture-02-pin-deepen is Op 200's remedy for a
clock-pin hole found short (Z0 lowered by the shortfall first): 01's #53 and
.0615 reamer sections only, so the spot never reaches the finished mouth and
the accepted stub bore is not reamed again.

Work frame (G54): the model frame moved to the front face: X0 Y0 the
register's axis (probed on the register), +Y the model's +Y (toward the
fixed jaw), Z0 the front face, so the stub hole lies on -Y and the clock-pin
hole near +Y.

Toolpath rules (owner rulings 2026-11-16): plunges at the cutting feed, real
G0 above the stock; reamers fed in and fed out.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "dt_cylinder_gear_tl_cam_fixture"
COMMENT = "MHA-DT-12-TL-01 cylinder gear cam turning fixture"
PROGRAM = "dt-cylinder-gear-tl-cam-fixture-01-holes"
DEEPEN = "dt-cylinder-gear-tl-cam-fixture-02-pin-deepen"
# Programs in order, each listing its operation keys, one section per
# group (a FreeCAD Job), joined at M6 tool changes.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    (
        "dt-cylinder-gear-tl-cam-fixture-01-holes",
        (
            ("spot",),
            ("stub_drill",),
            ("stub_ream",),
            ("pin_drill",),
            ("pin_ream",),
        ),
    ),
    (
        "dt-cylinder-gear-tl-cam-fixture-02-pin-deepen",
        (
            ("pin_drill",),
            ("pin_ream",),
        ),
    ),
)
# Each program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the saw, the lathe tool, the probe, the gauges and the
# files are not).
CAM_TOOLS = ("spot", "drill-23-64", "reamer-3740", "drill-53", "reamer-0615")
IN = 25.4
# ANSI #2 combined drill and countersink, 60° included, its pilot ground
# with a 118° point: the shop record names the tool, not its geometry.
CENTRE_DRILL = {
    "body_mm": 3 / 16 * IN,
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "point_deg": 60.0,
    "pilot_point_deg": 118.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# Plunges and drill R planes start this far above the stock top: real G0
# brings the tool down to it.
SAFE_MM = 1.0
# Moves between cuts run this far above the stock top.
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the gripped register; the
# parallels' length (6 in, shop-equipment fixtures.parallels-lms-1232),
# centred along the jaws under the body.
JAW_DEPTH_MM = IN
PARALLEL_LENGTH_MM = 6 * IN
# The vise jaws' height above the seat the parallels stand on (the shop's
# workholding.vise-pm-6 jaw_height_mm, 1.7695 in): the plan repeats it.
VISE_JAW_HEIGHT_MM = 44.9453
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01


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
        match = re.fullmatch(r"\{\{process\.(\w+)\}\}", value)
        if not match:
            raise ValueError(f"{what}: expected a number or {{{{process.<name>}}}}")
        return float(plan["parameters"][match.group(1)])
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    """Field ``key`` of the plan's milling cut ``name``."""
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _setting(
    plan: dict[str, Any], shop: dict[str, Any], cut: str
) -> tuple[float, float]:
    """(rpm, mm/min) of the shop setting the operation holding ``cut`` names
    (its literal ``in/min`` feed); the cut's own rpm and feed must agree."""
    op, _record_cut = _op_with_cut(plan, cut)
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    match = re.fullmatch(r"([\d.]+) in/min", record["feed"])
    if not match:
        raise ValueError(f"setting {op['settings']}: feed {record['feed']!r}")
    feed = float(match.group(1)) * IN
    for key, expected in (("rpm", rpm), ("feed_mm_min", feed)):
        if not math.isclose(_cut(plan, cut, key), expected, abs_tol=1e-3):
            raise ValueError(
                f"'{cut}' {key} {_cut(plan, cut, key):g} is not its setting's {expected:g}"
            )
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
    stated = float(plan["parameters"][key])
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth below the surface at which the #2 centre drill reaches ``dia``:
    on its pilot's 118° point under the pilot's diameter, on its 60°
    countersink between the pilot and the body."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not 0 < dia <= body or math.isclose(dia, pilot, abs_tol=1e-6):
        raise ValueError(
            f"spot Ø{dia:.3f} is not a point spot under the pilot Ø{pilot:.3f} "
            f"nor between the pilot and the body Ø{body:.3f}"
        )
    if dia < pilot:
        return dia / 2 / math.tan(math.radians(CENTRE_DRILL["pilot_point_deg"] / 2))
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _plunge(xy: tuple[float, float], z: float, clear: float) -> list[str]:
    """One feed in to ``z`` and a rapid out: a spot, or a drill in one feed."""
    clear, r_plane = _r(clear), _r(SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G0 Z{r_plane:.3f}",
        f"G0 Z{clear:.3f}",
    ]


def _fed(xy: tuple[float, float], z: float, clear: float) -> list[str]:
    """A plunge fed in and fed back out to the R plane (a reamer: a rapid
    out of a finished hole can score it)."""
    clear, r_plane = _r(clear), _r(SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G1 Z{r_plane:.3f} F{{feed}}",
        f"G0 Z{clear:.3f}",
    ]


def _pecked(
    xy: tuple[float, float], tip: float, peck: float, clear: float
) -> list[str]:
    """Drill from Z0 to ``tip`` in pecks of ``peck`` with a full retract to
    the R plane and a rapid back to just above the last peck. Moves to and
    from the hole run at ``clear``."""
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


def _band(feature: dict[str, Any], key: str) -> tuple[float, float]:
    low, high = feature[key]
    return float(low), float(high)


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The body as the route assumes it: the register on the model Z axis from
    the back face at z = 0 to the front face; the stub hole through along -Z
    from the front face on the -Y axis; the clock-pin hole blind along -Z
    from the front face, each stationed from the register's axis."""
    f = features["features"]
    if f["back_face"]["plane"]["value"] != 0.0:
        raise ValueError("back_face: expected the model's z = 0 plane")
    front = f["front_face"]
    thickness = float(front["plane"]["value"])
    if front["station_from"] != "back_face" or not math.isclose(
        thickness, float(front["station_nominal"]), abs_tol=1e-6
    ):
        raise ValueError("front_face: expected its station from the back face")
    register = f["register"]
    if (
        register["at"] != [0.0, 0.0, 0.0]
        or register["axis"] != [0.0, 0.0, 1.0]
        or not math.isclose(float(register["length_nominal"]), thickness, abs_tol=1e-6)
    ):
        raise ValueError("register: expected the model Z axis over the whole body")
    stub, pin = f["stub_hole"], f["clock_pin_hole"]
    for name, hole in (("stub_hole", stub), ("clock_pin_hole", pin)):
        if (
            hole["axis"] != [0.0, 0.0, -1.0]
            or not math.isclose(float(hole["at"][2]), thickness, abs_tol=1e-6)
            or hole["process"] != "ream"
        ):
            raise ValueError(f"{name}: expected reamed along -Z from the front face")
    if (
        not stub.get("thru")
        or stub["at"][0] != 0.0
        or stub["offset_from"] != "register"
        or stub["offset_axis"] != "y"
    ):
        raise ValueError("stub_hole: expected through on the Y axis, from the register")
    offset = _band(stub, "offset")
    if not offset[0] <= float(stub["at"][1]) <= offset[1]:
        raise ValueError("stub_hole: its centre lies outside its exported offset")
    if pin["station_x_from"] != "register" or pin["station_y_from"] != "register":
        raise ValueError("clock_pin_hole: expected its stations from the register")
    for axis, index in (("x", 0), ("y", 1)):
        low, high = _band(pin, f"station_{axis}")
        if not low <= float(pin["at"][index]) <= high:
            raise ValueError(f"clock_pin_hole: its {axis} lies outside its station")
    return {
        "thickness": thickness,
        "register_dia": float(register["nominal_dia"]),
        "register_least": _band(register, "dia")[0],
        "stub_xy": (float(stub["at"][0]), float(stub["at"][1])),
        "stub_dia": _band(stub, "dia"),
        "pin_xy": (float(pin["at"][0]), float(pin["at"][1])),
        "pin_dia": _band(pin, "dia"),
        "pin_depth": _band(pin, "depth"),
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    import cam_nc

    g = _geometry(features)
    p = plan["parameters"]
    thickness = g["thickness"]
    radius = g["register_dia"] / 2

    # The exported limits of the reamed sizes are the spec's ANALYSIS bands
    # (the sheet prints the reamers' sizes and the stub dowel as acceptance);
    # they bound this recipe's own consistency checks only.
    # Tools: each drill under its reamer, each reamer inside its band, each
    # spot under its drill.
    d23 = _shop_tool(plan, shop, "drill-23-64")["diameter_mm"]
    r374 = _shop_tool(plan, shop, "reamer-3740")["diameter_mm"]
    d53 = _shop_tool(plan, shop, "drill-53")["diameter_mm"]
    r615 = _shop_tool(plan, shop, "reamer-0615")["diameter_mm"]
    for name, dia, band in (
        ("reamer-3740", r374, g["stub_dia"]),
        ("reamer-0615", r615, g["pin_dia"]),
    ):
        if not band[0] - 1e-6 <= dia <= band[1] + 1e-6:
            raise ValueError(f"{name} Ø{dia} is outside its hole band {band}")
    if not d23 < r374 or not d53 < r615:
        raise ValueError("a drill is not under its reamer")
    for cut, dia in (
        ("stub drill", d23),
        ("stub ream", r374),
        ("pin drill", d53),
        ("pin ream", r615),
    ):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not its tool's Ø{dia}")
    for cut, key, drill in (
        ("stub spot", "spot_stub_dia_mm", d23),
        ("pin spot", "spot_pin_dia_mm", d53),
    ):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), p[key], abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not process.{key}")
        if p[key] >= drill:
            raise ValueError(f"'{cut}' is not under its drill")
    stub_spot = _spot_depth(p["spot_stub_dia_mm"])
    pin_spot = _spot_depth(p["spot_pin_dia_mm"])

    # Holding: the back face on a parallel along each jaw, the front face
    # (Z0) over the jaw tops, so the probe touches the register above them.
    _agree(
        plan,
        "front_over_jaws_mm",
        p["parallel_height_mm"] + thickness - VISE_JAW_HEIGHT_MM,
    )
    if not math.isclose(p["vise_jaw_height_mm"], VISE_JAW_HEIGHT_MM, abs_tol=1e-6):
        raise ValueError("process.vise_jaw_height_mm is not the vise's jaw height")
    jaw_top = VISE_JAW_HEIGHT_MM - p["parallel_height_mm"] - thickness
    # The probe's ball (the 1/8 in record) clears the jaw tops at its touch.
    ball = _shop_tool(plan, shop, "probe")["diameter_mm"]
    if -p["probe_below_in"] * IN - ball / 2 <= jaw_top:
        raise ValueError("the probe's ball does not clear the jaw tops at its touch")
    back = -thickness
    thick = p["parallel_thickness_mm"]
    gap = g["register_least"] / 2 - thick

    # Stub hole: through, the 23/64's full diameter drill_past_mm past the
    # back face and the reamer's end ream_past_mm past it, into the gap
    # between the parallels; its spot clear of nothing but the hole.
    stub_drill_tip = back - p["drill_past_mm"] - _point(d23)
    _agree(plan, "stub_drill_tip_mm", stub_drill_tip)
    stub_ream_tip = back - p["ream_past_mm"]
    _agree(plan, "stub_ream_tip_mm", stub_ream_tip)
    if p["ream_past_mm"] <= cam_nc.ream_full_diameter_past_min_mm(plan, "reamer-3740"):
        raise ValueError(
            "the stub reamer's full diameter does not reach the back face (cnc.ream-full-diameter)"
        )
    # Under the back face: air down to the vise's seat between the parallels.
    cam_nc.ream_end_face_clear(
        "reamer-3740",
        stub_ream_tip,
        back - p["drill_past_mm"],
        back,
        back - p["parallel_height_mm"],
    )
    if stub_drill_tip <= back - p["parallel_height_mm"]:
        raise ValueError("the 23/64 reaches the vise's seat")
    stub_xy = g["stub_xy"]
    if abs(stub_xy[1]) + r374 / 2 >= gap:
        raise ValueError("the stub hole runs into a parallel")
    # Clock-pin hole: blind from Z0. With the reamer's bevel up to
    # ream_bevel_max_in, the full-diameter floor stays in the printed depth
    # band; the drill's full diameter runs past the reamer's end, so the
    # reamer's flat end stays in drilled air; the drill's point stays in the
    # body.
    ream_station = p["pin_ream_station_in"] * IN
    drill_station = p["pin_drill_station_in"] * IN
    bevel = p["ream_bevel_max_in"] * IN
    pin_ream_tip = -ream_station
    _agree(plan, "pin_ream_tip_mm", pin_ream_tip)
    pin_drill_full = -drill_station
    pin_drill_tip = pin_drill_full - _point(d53)
    _agree(plan, "pin_drill_tip_mm", pin_drill_tip)
    cam_nc.ream_end_face_clear(
        "reamer-0615", pin_ream_tip, pin_drill_full, -math.inf, -math.inf
    )
    depth = g["pin_depth"]
    if ream_station - bevel < depth[0] - 1e-6 or ream_station > depth[1] + 1e-6:
        raise ValueError(
            f"the clock-pin floor {ream_station - bevel:.3f}..{ream_station:.3f} leaves {depth}"
        )
    if -pin_drill_tip >= thickness:
        raise ValueError("the #53's point leaves the body")
    # The two holes stand clear of each other (rule T21: each in solid).
    centres = math.dist(stub_xy, g["pin_xy"])
    if centres - r374 / 2 - r615 / 2 <= 0:
        raise ValueError("the clock-pin hole breaks into the stub hole")
    for name, xy, dia in (("stub", stub_xy, r374), ("pin", g["pin_xy"], r615)):
        if math.hypot(*xy) + dia / 2 >= g["register_least"] / 2:
            raise ValueError(f"the {name} hole breaks out of the register")
    for key, hole_depth in (
        ("stub drill", thickness + p["drill_past_mm"]),
        ("pin drill", drill_station),
    ):
        stated = _op_with_cut(plan, key)[0]
        if not math.isclose(
            float(stated["hole_depth_mm"]), hole_depth, abs_tol=PLAN_TOL_MM
        ):
            raise ValueError(f"'{key}' hole_depth_mm is not {hole_depth:.3f}")
    if _op_with_cut(plan, "stub drill")[0]["peck"] != "none":
        raise ValueError("'stub drill' is drilled in one feed: peck = \"none\"")
    pin_op = _op_with_cut(plan, "pin drill")[0]
    if pin_op["peck"] != {"step_mm": p["peck_53_mm"], "retract": "full"}:
        raise ValueError("'pin drill' peck is not process.peck_53_mm with full retract")
    if p["peck_53_mm"] > d53 + 1e-6:
        raise ValueError("'pin drill' pecks over its drill's diameter")
    # Each tool's least length out of the chuck (plan *_out_min_in, printed
    # at its tool change): the shortest that keeps the chuck's nose CLEAR_MM
    # over the highest thing under it (the front face; the jaw tops stand
    # below it) with that tool's deepest tip in the work, up to the next .01
    # in. Op 200's deepen lowers Z0 by the hole's shortfall, a few thousandths
    # taken from that clearance.
    if jaw_top > 0:
        raise ValueError("the vise jaws stand over the front face")
    for key, tip in (
        ("spot_out_min_in", min(-stub_spot, -pin_spot)),
        ("drill_23_out_min_in", stub_drill_tip),
        ("ream_3740_out_min_in", stub_ream_tip),
        ("drill_53_out_min_in", pin_drill_tip),
        ("ream_0615_out_min_in", pin_ream_tip),
    ):
        need = math.ceil(round((CLEAR_MM - tip) / IN * 100, 6)) / 100
        if not math.isclose(p[key], need, abs_tol=1e-9):
            raise ValueError(
                f"process.{key} {p[key]:g}: the shortest that keeps the chuck "
                f"{CLEAR_MM:g} mm over the front face is {need:.2f}"
            )
    # The Z touch station lies on the front face clear of both holes.
    touch = (p["z_touch_x_in"] * IN, 0.0)
    for xy, dia in ((stub_xy, r374), (g["pin_xy"], r615)):
        if math.dist(touch, xy) - dia / 2 <= ball:
            raise ValueError("the Z touch lands on a hole")
    if touch[0] + ball / 2 >= radius:
        raise ValueError("the Z touch is off the front face")

    cuts = ("stub spot", "stub drill", "stub ream", "pin drill", "pin ream")
    speeds = {name: _setting(plan, shop, name) for name in (*cuts, "pin spot")}
    for names, key in (
        (("stub spot", "pin spot"), "spot_feed_per_min_mm"),
        (("stub drill",), "drill_23_feed_per_min_mm"),
        (("stub ream",), "ream_3740_feed_per_min_mm"),
        (("pin drill",), "drill_53_feed_per_min_mm"),
        (("pin ream",), "ream_0615_feed_per_min_mm"),
    ):
        for name in names:
            if not math.isclose(speeds[name][1], p[key], abs_tol=1e-3):
                raise ValueError(f"'{name}' feed is not process.{key}")

    names = {t["id"]: t["name"] for t in plan["tools"]}
    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # Frame (model point q -> axes · (q - origin)): the model's axes, Z0 the
    # front face.
    frames = {
        "top": {
            "origin": [0.0, 0.0, thickness],
            "axes": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        }
    }
    stock = ((-radius, radius), (-radius, radius), (back, 0.0))

    def section(
        tool: str, dia: float, shape: str, cut: str, tip: float | None
    ) -> dict[str, Any]:
        rpm, feed = speeds[cut]
        return {
            "tool": tool,
            "dia": dia,
            "shape": shape,
            "rpm": rpm,
            "feed": feed,
            "plunge": feed,
            "tip_angle": tip,
            "frame": "top",
            "stock": stock,
        }

    stub = [_r(stub_xy[0]), _r(stub_xy[1])]
    pin = [_r(g["pin_xy"][0]), _r(g["pin_xy"][1])]
    clear = CLEAR_MM
    jobs = [
        {
            **section(
                "spot",
                CENTRE_DRILL["body_mm"],
                "drill",
                "stub spot",
                CENTRE_DRILL["point_deg"],
            ),
            "label": "spots",
            "ops": [
                [
                    "spot",
                    "spot the stub and clock-pin holes",
                    _plunge(stub, -stub_spot, clear) + _plunge(pin, -pin_spot, clear),
                ]
            ],
        },
        {
            **section("drill-23-64", d23, "drill", "stub drill", DRILL_POINT_DEG),
            "label": "stub drill",
            "ops": [
                [
                    "stub_drill",
                    "drill 23/64 through",
                    _plunge(stub, stub_drill_tip, clear),
                ]
            ],
        },
        {
            **section("reamer-3740", r374, "reamer", "stub ream", None),
            "label": "stub ream",
            "ops": [
                ["stub_ream", "ream .3740 through", _fed(stub, stub_ream_tip, clear)]
            ],
        },
        {
            **section("drill-53", d53, "drill", "pin drill", DRILL_POINT_DEG),
            "label": "pin drill",
            "ops": [
                [
                    "pin_drill",
                    "drill #53 blind",
                    _pecked(pin, pin_drill_tip, p["peck_53_mm"], clear),
                ]
            ],
        },
        {
            **section("reamer-0615", r615, "reamer", "pin ream", None),
            "label": "pin ream",
            "ops": [["pin_ream", "ream .0615 blind", _fed(pin, pin_ream_tip, clear)]],
        },
    ]

    # Keep-outs: the jaws on the register's equator across the jaws' width,
    # their tops jaw_top from Z0; the parallels under the back face, from the
    # jaws in to the gap.
    half_w = p["vise_jaw_width_mm"] / 2
    half_p = PARALLEL_LENGTH_MM / 2
    boxes = [
        _box(
            "moving jaw", (-half_w, half_w), (-radius - JAW_DEPTH_MM, -radius), jaw_top
        ),
        _box("fixed jaw", (-half_w, half_w), (radius, radius + JAW_DEPTH_MM), jaw_top),
        _box("moving-jaw parallel", (-half_p, half_p), (-radius, -gap), back),
        _box("fixed-jaw parallel", (-half_p, half_p), (gap, radius), back),
    ]

    def hole_checks(
        centres: list[list[float]], bottom: float, radius_: float
    ) -> list[list[Any]]:
        return [
            ["holes", {"centres": centres, "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": 0.0, "open_holes": [c[:2] for c in centres]}],
            ["vertical_below_top", {"z_top": 0.0}],
            ["air_feed", {"z_top": 0.0}],
            ["keep_out", {"radius": radius_, "boxes": boxes}],
        ]

    t = numbers
    rpms = [speeds[cut][0] for cut in cuts]
    expect: list[list[Any]] = [
        [
            PROGRAM,
            "tool_changes",
            {"z_top": 0.0, "tools": [t[k] for k in CAM_TOOLS], "loads_first": True},
        ],
        [PROGRAM, "spindle", {"rpm": [[rpm] for rpm in rpms]}],
        [PROGRAM, "pauses", {"z_top": 0.0, "count": 0}],
        [PROGRAM, "depth", {"z_min": _r(stub_drill_tip)}],
    ]
    for k, (centres, bottom, dia) in enumerate(
        (
            ([stub, [*pin, _r(-pin_spot)]], -stub_spot, CENTRE_DRILL["body_mm"]),
            ([stub], stub_drill_tip, d23),
            ([stub], stub_ream_tip, r374),
            ([pin], pin_drill_tip, d53),
            ([pin], pin_ream_tip, r615),
        )
    ):
        expect += [
            [f"{PROGRAM}@{k}", check, kwargs]
            for check, kwargs in hole_checks(centres, bottom, dia / 2)
        ]
    for k in (2, 4):
        expect.append([f"{PROGRAM}@{k}", "feed_out", {"z_top": 0.0}])
    # The deepen file: the #53 and the .0615 reamer in the clock-pin hole
    # only, their paths 01's (the shortfall is taken by lowering Z0).
    expect += [
        [
            DEEPEN,
            "tool_changes",
            {
                "z_top": 0.0,
                "tools": [t["drill-53"], t["reamer-0615"]],
                "loads_first": True,
            },
        ],
        [
            DEEPEN,
            "spindle",
            {"rpm": [[speeds[c][0]] for c in ("pin drill", "pin ream")]},
        ],
        [DEEPEN, "pauses", {"z_top": 0.0, "count": 0}],
        [DEEPEN, "depth", {"z_min": _r(pin_drill_tip)}],
    ]
    for k, (bottom, dia) in enumerate(((pin_drill_tip, d53), (pin_ream_tip, r615))):
        expect += [
            [f"{DEEPEN}@{k}", check, kwargs]
            for check, kwargs in hole_checks([pin], bottom, dia / 2)
        ]
    expect.append([f"{DEEPEN}@1", "feed_out", {"z_top": 0.0}])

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
        "frames": frames,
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
    models = {
        key: rt.import_step(
            doc, f"Body {key}", ctx["step"], frame["origin"], frame["axes"]
        )
        for key, frame in ctx["frames"].items()
    }
    ops: dict[str, Any] = {}
    for section in ctx["jobs"]:
        target = rt.job(
            doc, section["label"], [models[section["frame"]]], section["stock"]
        )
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

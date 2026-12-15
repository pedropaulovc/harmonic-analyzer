"""FreeCAD CAM recipe for MHA-PD-29, the transgear front nut.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The nut's sizes come
from the feature export (the outside, the faces' planes, the spanner holes'
centres, depth and circle, the set-screw tap's station and reach, the
thread); the slug, the parallels, the spots, the pecks and the feeds from
``plan.toml`` ``[parameters]`` and ``milling_cuts``; the drills' diameters
and the speeds from the shop (``shop/``). Every path is written here
(``rt.custom``): straight lines a recipe can state exactly. Typed here,
because no record carries them: the #1 centre drill's catalogue geometry
(it sets the spot depths), the twist drills' 118° point, the machine's Z
top for the tap file's retract, the approach, safe and clearance heights
and the vise jaws' depth (keep-out shapes only).

Route (plan text in ``plan.toml``): the nut is turned, drilled and tapped
#4-40 on the lathe on the end of the bar (no NC) and parted off on a .90
slug, the nut, its kerf and an uncut stub of the 1/2 in bar. Setup 2 stands
the slug on its parted end on a 1-1/4 in parallel at each jaw, gripped on
the stub: pd-transgear-front-nut-01-spanner-holes spots and drills the two 1/16
spanner holes in the front face. Setup 3 lays the slug along the jaws,
gripped across the stub on two parallels' inner top edges, the nut out past
the jaws' left face, turned until the 1/16 drill's shank reads the same Z
in either spanner hole: pd-transgear-front-nut-02-set-screw spots with the
#1 centre drill and drills 3/64 down through the wall into the thread;
pd-transgear-front-nut-03-set-screw-tap brings the tap guide over it for
tapping #0-80 by hand. Setup 4 parts the nut off the stub on the lathe.

Work frames (G54):
- pd-transgear-front-nut-01-spanner-holes: X0 Y0 the turned outside's axis,
  Z0 the front face, the holes on the X axis (their clocking is free until
  Setup 3 clocks the tap from them).
- pd-transgear-front-nut-02-set-screw/-03-set-screw-tap: X0 the front face,
  +X along the slug toward the stub; Y0 the axis; Z0 the outside's top line,
  the tap's side (the model's +Y) up.

Toolpath rules (owner rulings 2026-11-16): plunges at the cutting feed, real
G0 above the stock. The hole is tapped by hand (FluidNC cannot rigid-tap;
owner, Pedro, 2026-11-17), the T-handle wrench's centre hole on the spring
point of the Fisher tap guide in the 1/2 in R8 collet (owner, Pedro,
2026-11-21), spindle off, the operator jogging Z down to push the point
home. FluidNC refuses jogs while an M0 holds the program (FluidNC wiki,
"Single Block Mode",
http://wiki.fluidnc.com/en/features/single_block_mode), so the tap stop is
a file of its own that ends with M30 over its hole.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "pd_transgear_front_nut"
COMMENT = "MHA-PD-29 transgear front nut"
# Programs in order, each listing its operation keys. A program whose keys
# are grouped in tuples is one section per group (a FreeCAD Job), joined at
# M6 tool changes; the tap stop is a manual section, a file of its own.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("pd-transgear-front-nut-01-spanner-holes", (("spanner_spot",), ("spanner_drill",))),
    ("pd-transgear-front-nut-02-set-screw", (("tap_spot",), ("tap_drill",))),
    ("pd-transgear-front-nut-03-set-screw-tap", ("tap_stop",)),
)
# Every program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment cnc.toml cnc.vise-grip):
# cam:pd_transgear_front_nut fails on a vise setup off the parallels the rule
# picks.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the lathe tools, the taps, the gauges and the files are
# not).
CAM_TOOLS = ("spot-1", "drill-1-16", "drill-3-64", "tap-guide")
IN = 25.4
# ANSI #1 combined drill and countersink, 60° included, its pilot ground
# with a 118° point: the shop records name the tool, not its geometry.
CENTRE_DRILL = {
    "body_mm": 1 / 8 * IN,
    "pilot_mm": 3 / 64 * IN,
    "pilot_length_mm": 3 / 64 * IN,
    "point_deg": 60.0,
    "pilot_point_deg": 118.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# The tap file's first motion: G53 G0 to machine Z0, the homed top (owner,
# Pedro, answered in person 2026-11-21: machine Z = 0 is the top of travel
# after homing).
MACHINE_Z_TOP_MM = 0.0
# Plunges and drill R planes start this far above the stock top: real G0
# brings the tool down to it.
SAFE_MM = 1.0
# Moves between cuts run this far above the stock top (or the jaw tops).
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the gripped part; the
# lying hold's parallels (6 in long, inside the jaws) are kept out over the
# jaws' whole width.
JAW_DEPTH_MM = IN
# The least air the recipe leaves between a drill and a face it runs
# beside.
AIR_MIN_MM = 0.2
# The lathe setups: the blade's chuck-side face at least this far from the
# jaw fronts when it parts off.
BLADE_ROOM_MM = 2.0
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# A drill against its hole's printed band: the shop records the 3/64's
# nominal (1.190625), the band's floor is that size rounded to 1.191.
SIZE_TOL_MM = 0.001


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
    """Depth below the surface at which the #1 centre drill reaches ``dia``,
    on its pilot's 118° point: the plan spots under the pilot only."""
    pilot = CENTRE_DRILL["pilot_mm"]
    if not 0 < dia < pilot:
        raise ValueError(f"spot Ø{dia:.3f} is not a point spot under the pilot Ø{pilot:.3f}")
    return dia / 2 / math.tan(math.radians(CENTRE_DRILL["pilot_point_deg"] / 2))


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _plunge(xy: tuple[float, float], top: float, z: float, clear: float) -> list[str]:
    """One feed from the R plane over ``top`` to ``z``, a rapid back out."""
    clear, r_plane = _r(clear), _r(top + SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G0 Z{r_plane:.3f}",
        f"G0 Z{clear:.3f}",
    ]


def _pecked(
    xy: tuple[float, float], top: float, tip: float, peck: float, clear: float
) -> list[str]:
    """Feed from ``top`` to ``tip`` in pecks of ``peck`` with a full retract
    to the R plane and a rapid back to just above the last peck. Moves to
    and from the hole run at ``clear``."""
    clear, r_plane = _r(clear), _r(top + SAFE_MM)
    depths = []
    depth = top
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


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The nut as the route assumes it: on the model Z axis, the rear face
    (datum_end) at z = 0, the front face (far_end) toward +Z, the outside
    from the rear face to the bevel's foot; the thread through on the axis;
    the two spanner holes into the front face along -Z on one circle on the
    model's X axis; the set-screw tap radial from the outside on +Y into the
    thread, stationed from the rear face."""
    f = features["features"]

    def plane(name: str) -> float:
        return f[name]["plane"]["value"]

    if plane("datum_end") != 0.0:
        raise ValueError("datum_end: expected the model's z = 0 plane")
    front = plane("far_end")
    if not front > 0.0:
        raise ValueError("far_end: expected the front face up Z")
    outer, tap, thread = f["outer"], f["set_screw_tap"], f["tap"]
    for name in ("outer", "tap"):
        if f[name]["at"][:2] != [0.0, 0.0] or abs(f[name]["axis"][2]) != 1.0:
            raise ValueError(f"{name}: expected on the model Z axis")
    if not thread["thru"]:
        raise ValueError("tap: expected through")
    holes = []
    for k in (1, 2):
        hole = f[f"spanner_hole_{k}"]
        x, y, z = hole["at"]
        if hole["axis"] != [0.0, 0.0, -1.0] or y != 0.0 or not math.isclose(z, front, abs_tol=1e-6):
            raise ValueError(
                f"spanner_hole_{k}: expected into the front face along -Z on the model's X axis"
            )
        low, high = hole["bolt_circle_dia"]
        if not low <= 2 * abs(x) <= high:
            raise ValueError(f"spanner_hole_{k}: its centre lies off its printed circle")
        holes.append((x, y))
    if not math.isclose(holes[0][0], -holes[1][0], abs_tol=1e-6):
        raise ValueError("spanner holes: expected opposite on one diameter")
    outer_r = outer["nominal_dia"] / 2
    station = tap["station_nominal"]
    if (
        tap["axis"] != [0.0, -1.0, 0.0]
        or tap["at"][0] != 0.0
        or not math.isclose(tap["at"][1], outer_r, abs_tol=1e-6)
        or tap["into"] != "tap"
    ):
        raise ValueError(
            "set_screw_tap: expected radial along -Y from the outside on +Y, into the thread"
        )
    if tap["station_from"] != "datum_end" or not math.isclose(
        tap["at"][2], station, abs_tol=1e-6
    ):
        raise ValueError("set_screw_tap: expected its station from the rear face")
    bevel_foot = outer["span"][1]
    if not 0.0 < station < bevel_foot:
        raise ValueError("set_screw_tap: expected on the outside, short of the bevel")
    return {
        "front": front,
        "length_band": f["far_end"]["length"],
        "outer_dia": outer["nominal_dia"],
        "outer_band": outer["dia"],
        "bevel_foot": bevel_foot,
        "face_dia": f["bevel"]["face_dia"],
        "thread_dia": thread["nominal_dia"],
        "holes": holes,
        "hole_dia": f["spanner_hole_1"]["dia"],
        "hole_depth": f["spanner_hole_1"]["depth"],
        "bolt_circle": f["spanner_hole_1"]["bolt_circle_dia_nominal"],
        "station": station,
        "tap_dia": tap["dia"],
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]

    # Lathe claims the traveler states (no NC). Setup 1's stickout holds the
    # facing, the slug, its kerf and the blade's room; the outside runs past
    # the nut's part-off and its kerf, short of the slug's end; the slug
    # leaves a stub at least the shop's least vise grip under the turned
    # outside. Setup 4's stickout holds the nut and its kerf.
    length = g["front"]
    if not math.isclose(p["part_off_in"], length / IN + p["length_allowance_in"], abs_tol=1e-4):
        raise ValueError("process.part_off_in is not the length plus its allowance")
    if not math.isclose(p["bar_use_in"], p["face_allowance_in"] + p["slug_in"] + p["part_kerf_in"], abs_tol=1e-4):
        raise ValueError("process.bar_use_in is not the faced slug and its kerf")
    if p["stickout_mm"] < p["bar_use_in"] * IN + BLADE_ROOM_MM:
        raise ValueError("process.stickout_mm leaves the blade no room clear of the jaws")
    if p["outer_run_in"] < p["part_off_in"] + p["part_kerf_in"]:
        raise ValueError("process.outer_run_in stops short of the nut's kerf")
    stub = (p["slug_in"] - p["outer_run_in"]) * IN
    if stub < shop["limits"]["vise_grip_min_mm"]:
        raise ValueError("process.slug_in leaves a stub under the shop's least vise grip")
    if p["partoff_stickout_mm"] < (p["part_off_in"] + p["part_kerf_in"]) * IN + BLADE_ROOM_MM:
        raise ValueError("process.partoff_stickout_mm leaves the blade no room clear of the jaws")
    if p["partoff_stickout_mm"] > p["slug_in"] * IN - shop["limits"]["vise_grip_min_mm"]:
        raise ValueError("process.partoff_stickout_mm leaves the 3-jaw too little of the stub")
    if p["tap_drill_run_in"] < p["tap_mark_in"] or p["tap_drill_run_in"] < p["part_off_in"] + p["part_kerf_in"]:
        raise ValueError("process.tap_drill_run_in stops short of the tap's point or the kerf")
    leg = features["features"]["bevel"]["leg_nominal"]
    angle = features["features"]["bevel"]["angle_nominal"]
    if not math.isclose(p["bevel_dia_step_in"], 2 * leg / IN * math.tan(math.radians(angle)), abs_tol=0.0006):
        raise ValueError("process.bevel_dia_step_in is not twice the bevel's leg × tan of its angle")
    filed = [p["length_file_min_in"] * IN, p["length_file_max_in"] * IN]
    if not g["length_band"][0] <= filed[0] < filed[1] <= g["length_band"][1]:
        raise ValueError("the bench's filing band is not inside the drawing's length")
    # The tap drilled from the front face before the rear face is made: on
    # the filing band's ends, its station stays in its printed band.
    tap_from_front = length - g["station"]
    _agree(plan, "tap_x_mm", tap_from_front)
    station_band = features["features"]["set_screw_tap"]["station"]
    for filed_length in filed:
        if not station_band[0] <= filed_length - tap_from_front <= station_band[1]:
            raise ValueError("the filing band moves the set screw's station off its band")

    # Tools: the spots under their drills; the 1/16 and the 3/64 inside
    # their bands.
    d116 = _shop_tool(plan, shop, "drill-1-16")["diameter_mm"]
    d364 = _shop_tool(plan, shop, "drill-3-64")["diameter_mm"]
    for name, dia, band in (
        ("drill-1-16", d116, g["hole_dia"]),
        ("drill-3-64", d364, g["tap_dia"]),
    ):
        if not band[0] - SIZE_TOL_MM <= dia <= band[1]:
            raise ValueError(f"{name} Ø{dia} is outside its hole band {band}")
    for cut, dia in (("spanner drill", d116), ("tap drill", d364)):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not its tool's Ø{dia}")
    for cut, drill in (("spanner spot", d116), ("tap spot", d364)):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), p["spot_dia_mm"], abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not process.spot_dia_mm")
        if p["spot_dia_mm"] >= drill:
            raise ValueError(f"the '{cut}' is not under its drill")
    spot = _spot_depth(p["spot_dia_mm"])

    cuts = ("spanner spot", "spanner drill", "tap spot", "tap drill")
    speeds = {name: _setting(plan, shop, name) for name in cuts}
    for names, key in (
        (("spanner spot", "tap spot"), "spot_feed_per_min_mm"),
        (("spanner drill", "tap drill"), "drill_feed_per_min_mm"),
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
    half_w = p["vise_jaw_width_mm"] / 2
    bar_r = p["bar_dia_in"] * IN / 2
    outer_r = g["outer_dia"] / 2
    slug = p["slug_in"] * IN
    turned = p["outer_run_in"] * IN

    def section(
        tool: str, dia: float, shape: str, cut: str, tip: float | None, frame: str, stock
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
            "frame": frame,
            "stock": stock,
        }

    # --- pd-transgear-front-nut-01-spanner-holes: the slug on its parted
    # end on a parallel at each jaw, gripped on its stub. Z0 the front face. --
    grip = p["vise_jaw_height_mm"] - p["upright_parallel_mm"]
    if grip < shop["limits"]["vise_grip_min_mm"]:
        raise ValueError("process.upright_parallel_mm: the jaws grip the slug under the shop's least")
    if grip < shop["limits"]["vise_grip_fraction_min"] * slug:
        raise ValueError("process.upright_parallel_mm: the jaws grip under the shop's least fraction")
    front_jaw_top = -slug + grip
    _agree(plan, "front_over_jaws_mm", -front_jaw_top)
    # The jaw tops stay under the turned outside's end: the jaws bear on the
    # uncut stub alone.
    import cam_nc

    if front_jaw_top > -turned - cam_nc.jaw_clearance_min_mm():
        raise ValueError("process.upright_parallel_mm: the jaw tops reach the turned outside")
    # The spanner holes' full diameter at the depth band's middle, one feed.
    stated = _op_with_cut(plan, "spanner drill")[0]
    hole_depth = sum(g["hole_depth"]) / 2
    _agree(plan, "spanner_depth_mm", hole_depth)
    if stated["hole_depth_mm"] != "{{process.spanner_depth_mm}}":
        raise ValueError("'spanner drill' hole_depth_mm is not {{process.spanner_depth_mm}}")
    if stated["peck"] != "none":
        raise ValueError("'spanner drill' is one feed: peck = \"none\"")
    spanner_tip = -(hole_depth + _point(d116))
    _agree(plan, "spanner_drill_tip_mm", spanner_tip)
    # The 1/16 enters square on the front face's flat, inside the bevel's
    # edge, and stays clear of the thread (the drawing's walls).
    for x, _y in g["holes"]:
        if abs(x) + d116 / 2 > g["face_dia"] / 2 - AIR_MIN_MM:
            raise ValueError("a spanner hole runs onto the bevel")
        if abs(x) - d116 / 2 < g["thread_dia"] / 2 + AIR_MIN_MM:
            raise ValueError("a spanner hole runs into the thread")
    # Nothing stands over the front face: moves between cuts run CLEAR_MM
    # over it, and the chuck stays above that at the deepest tip.
    spanner_clear = CLEAR_MM
    if p["spanner_tool_out_min_in"] * IN < spanner_clear - spanner_tip:
        raise ValueError("process.spanner_tool_out_min_in: the chuck reaches the front face")
    hole_xy = [[_r(x), _r(y)] for x, y in g["holes"]]
    upright_stock = ((-bar_r, bar_r), (-bar_r, bar_r), (-slug, 0.0))
    jobs = [
        {
            **section(
                "spot-1", CENTRE_DRILL["body_mm"], "drill", "spanner spot",
                CENTRE_DRILL["point_deg"], "upright", upright_stock,
            ),
            "label": "spanner spots",
            "ops": [
                [
                    "spanner_spot",
                    "spot the two spanner holes",
                    [line for xy in hole_xy for line in _plunge(xy, 0.0, -spot, spanner_clear)],
                ]
            ],
        },
        {
            **section(
                "drill-1-16", d116, "drill", "spanner drill", DRILL_POINT_DEG, "upright",
                upright_stock,
            ),
            "label": "spanner drill",
            "ops": [
                [
                    "spanner_drill",
                    "drill the 1/16 spanner holes",
                    [line for xy in hole_xy for line in _plunge(xy, 0.0, spanner_tip, spanner_clear)],
                ]
            ],
        },
    ]
    upright_boxes = [
        _box("moving jaw", (-half_w, half_w), (-bar_r - JAW_DEPTH_MM, -bar_r), front_jaw_top),
        _box("fixed jaw", (-half_w, half_w), (bar_r, bar_r + JAW_DEPTH_MM), front_jaw_top),
    ]
    upright_circles = [
        {"name": "stub", "centre": [0.0, 0.0], "radius": bar_r, "z_top": -turned},
    ]

    # --- pd-transgear-front-nut-02-set-screw/-03-set-screw-tap: lying along
    # the jaws, gripped across the stub on the parallels' inner top edges;
    # Z0 the nut's top line. -------------------------------------------------
    thickness = p["parallel_thickness_mm"]
    gap = 2 * bar_r - 2 * thickness
    drop = math.sqrt(bar_r**2 - (gap / 2) ** 2)  # the axis above the parallels' tops
    _agree(plan, "cross_axis_height_mm", drop)
    cross_jaw_top = p["vise_jaw_height_mm"] - p["parallel_height_mm"] - drop - outer_r
    _agree(plan, "cross_jaw_top_mm", cross_jaw_top)
    lying_grip = slug - turned
    if lying_grip < shop["limits"]["vise_grip_min_mm"]:
        raise ValueError("the stub is under the shop's least vise grip")
    # The stub's turned end on the jaws' left face: past it the nut and the
    # turned length overhang.
    _agree(plan, "cross_overhang_mm", turned)
    tap_x = tap_from_front
    # The #1 centre drill's body, above its pilot, stays on the nut short of
    # the stub's shoulder; the 3/64 stays off the bevel's foot.
    if tap_x + CENTRE_DRILL["body_mm"] / 2 > turned - AIR_MIN_MM:
        raise ValueError("the #1 centre drill's body reaches the stub's shoulder")
    if tap_x - d364 / 2 < length - g["bevel_foot"] + AIR_MIN_MM:
        raise ValueError("the 3/64 runs into the bevel")
    # The tap stack's ceiling (-03-set-screw-tap, the same hold): spindle-to-
    # table maximum less the tool-change clearance, the vise bed, the
    # parallels, the nut's top line above them and the collet's gauge,
    # rounded down to .01 in; the tap in its wrench that less the guide.
    machine = shop["machines"]["pm-30mv"]
    stack = (
        machine["spindle_to_table_mm"][1]
        - shop["limits"]["tool_change_clearance_mm"]
        - p["vise_bed_height_mm"]
        - p["parallel_height_mm"]
        - (drop + outer_r)
        - p["r8_collet_gauge_mm"]
    )
    stack = math.floor(stack / 0.254 + 1e-9) * 0.254
    _agree(plan, "tap_stack_max_mm", stack)
    _agree(
        plan, "tap_wrench_reach_max_mm",
        math.floor((stack - 3.125 * IN) / 0.254 + 1e-9) * 0.254,
    )
    # The 3/64's full diameter runs to the thread's axis (the tap's point
    # follows it there); its point stays off the thread's far wall.
    tap_tip = -(outer_r + _point(d364))
    _agree(plan, "tap_drill_tip_mm", tap_tip)
    if -tap_tip >= outer_r + g["thread_dia"] / 2 - AIR_MIN_MM:
        raise ValueError("the 3/64's point reaches the thread's far wall")
    _agree(plan, "tap_tip_below_jaw_top_mm", cross_jaw_top - tap_tip)
    stated = _op_with_cut(plan, "tap drill")[0]
    if stated["hole_depth_mm"] != "{{cad.set_screw_tap_into_axis_mm}}":
        raise ValueError(
            "'tap drill' hole_depth_mm is not {{cad.set_screw_tap_into_axis_mm}}"
        )
    if stated["peck"] != {"step_mm": p["peck_3_64_mm"], "retract": "full"}:
        raise ValueError("'tap drill' peck is not process.peck_3_64_mm with full retract")
    if p["peck_3_64_mm"] > d364 + 1e-6:
        raise ValueError("process.peck_3_64_mm pecks over the 3/64's diameter")
    # Setup 3 turns the slug until a shank in either spanner hole reads the
    # same Z: the holes' line then lies level, 90° from the tap. Turned by
    # the title block's angular tolerance, the two readings differ by the
    # circle's diameter × its sine. Stated to 0.1 µm: the plan prints it.
    angular = features["general_tolerances"]["angular_deg"]
    orient = g["bolt_circle"] * math.sin(math.radians(angular))
    if not math.isclose(p["orient_band_mm"], orient, abs_tol=1e-4):
        raise ValueError(
            f"process.orient_band_mm {p['orient_band_mm']:g}, the recipe computes "
            f"{orient:.4f} (the circle's diameter × the sine of {angular:g}°)"
        )
    tap_xy = [_r(tap_x), 0.0]
    stub_top = bar_r - outer_r
    cross_clear = max(cross_jaw_top, stub_top) + CLEAR_MM
    if p["tap_tool_out_min_in"] * IN < cross_clear - tap_tip:
        raise ValueError("process.tap_tool_out_min_in: the chuck reaches the jaw tops")
    lying_stock = ((0.0, slug), (-bar_r, bar_r), (-outer_r - bar_r, stub_top))
    jobs += [
        {
            **section(
                "spot-1", CENTRE_DRILL["body_mm"], "drill", "tap spot",
                CENTRE_DRILL["point_deg"], "lying", lying_stock,
            ),
            "label": "tap spot",
            "ops": [["tap_spot", "spot the set-screw hole", _plunge(tap_xy, 0.0, -spot, cross_clear)]],
        },
        {
            **section(
                "drill-3-64", d364, "drill", "tap drill", DRILL_POINT_DEG, "lying", lying_stock
            ),
            "label": "tap drill",
            "ops": [
                [
                    "tap_drill",
                    "drill 3/64 into the thread",
                    _pecked(tap_xy, 0.0, tap_tip, p["peck_3_64_mm"], cross_clear),
                ]
            ],
        },
    ]
    # The tap stop: the tap guide loaded by the file's own M6 (its %msg
    # names the hole), Z to the machine's top in machine coordinates before
    # any XY, over the hole, M30: the controller ends Idle, so the operator
    # can jog the guide's point down into the wrench.
    manual = {
        "tap_stop": {
            "tool": numbers["tap-guide"],
            "label": names["tap-guide"],
            "setting": "SPINDLE STAYS OFF. NEXT: 0-80 TAP IN THE SET-SCREW HOLE",
            "gcode": [
                f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
                f"G0 X{tap_xy[0]:.3f} Y{tap_xy[1]:.3f}",
                "(0-80 TAP IN THE SET-SCREW HOLE. JOG Z DOWN TO PUSH THE GUIDE POINT HOME IN THE WRENCH."
                " TAP BY HAND TO THE NOTED DRO Z, READ WITH THE POINT PUSHED HOME. JOG Z UP CLEAR)",
                "M30",
            ],
            "at": tap_xy,
        }
    }
    # Keep-outs: the jaws across the stub from the jaws' left face (the
    # stub's shoulder) rightward, their tops cross_jaw_top above Z0; the
    # parallels under it, their tops at the axis less the drop; the stub
    # itself, standing over the nut's top line.
    jaws_x = (turned, turned + p["vise_jaw_width_mm"])
    par_top = -outer_r - drop
    lying_boxes = [
        _box("moving jaw", jaws_x, (-bar_r - JAW_DEPTH_MM, -bar_r), cross_jaw_top),
        _box("fixed jaw", jaws_x, (bar_r, bar_r + JAW_DEPTH_MM), cross_jaw_top),
        _box("moving-jaw parallel", jaws_x, (-bar_r, -gap / 2), par_top),
        _box("fixed-jaw parallel", jaws_x, (gap / 2, bar_r), par_top),
        _box("stub", (turned, slug), (-bar_r, bar_r), stub_top),
    ]
    # Model point p -> axes · (p - origin). Upright: X0 Y0 the axis, Z0 the
    # front face. Lying: X0 the front face, +X toward the rear face (the
    # model's -Z); Y0 the axis (the model's -X); Z0 the outside's top line
    # on the model's +Y, up.
    frames = {
        "upright": {
            "origin": [0.0, 0.0, length],
            "axes": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        },
        "lying": {
            "origin": [0.0, outer_r, length],
            "axes": [[0, 0, -1], [-1, 0, 0], [0, 1, 0]],
        },
    }

    def hole_checks(
        centres: list[list[float]], bottom: float, radius_: float, boxes, circles=()
    ) -> list[list[Any]]:
        return [
            ["holes", {"centres": centres, "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": 0.0, "open_holes": centres}],
            ["vertical_below_top", {"z_top": 0.0}],
            ["air_feed", {"z_top": 0.0}],
            ["keep_out", {"radius": radius_, "boxes": boxes, "circles": list(circles)}],
        ]

    t = numbers
    expect: list[list[Any]] = []
    for name, tools, cuts_of, z_min, pauses_top in (
        (
            "pd-transgear-front-nut-01-spanner-holes",
            ("spot-1", "drill-1-16"),
            ("spanner spot", "spanner drill"),
            spanner_tip,
            spanner_clear - CLEAR_MM,
        ),
        (
            "pd-transgear-front-nut-02-set-screw",
            ("spot-1", "drill-3-64"),
            ("tap spot", "tap drill"),
            tap_tip,
            cross_clear - CLEAR_MM,
        ),
    ):
        expect += [
            [
                name,
                "tool_changes",
                {"z_top": _r(pauses_top), "tools": [t[k] for k in tools], "loads_first": True},
            ],
            [name, "spindle", {"rpm": [[speeds[cut][0]] for cut in cuts_of]}],
            [name, "pauses", {"z_top": _r(pauses_top), "count": 0}],
            [name, "depth", {"z_min": _r(z_min)}],
        ]
    sections = (
        (
            "pd-transgear-front-nut-01-spanner-holes@0",
            hole_xy, -spot, CENTRE_DRILL["pilot_mm"], upright_boxes, upright_circles,
        ),
        (
            "pd-transgear-front-nut-01-spanner-holes@1",
            hole_xy, spanner_tip, d116, upright_boxes, upright_circles,
        ),
        (
            "pd-transgear-front-nut-02-set-screw@0",
            [tap_xy], -spot, CENTRE_DRILL["pilot_mm"], lying_boxes, (),
        ),
        ("pd-transgear-front-nut-02-set-screw@1", [tap_xy], tap_tip, d364, lying_boxes, ()),
    )
    for program, centres, bottom, dia, boxes, circles in sections:
        expect += [
            [program, check, kwargs]
            for check, kwargs in hole_checks(centres, bottom, dia / 2, boxes, circles)
        ]
    expect += [
        [
            "pd-transgear-front-nut-03-set-screw-tap",
            "tap_stop",
            {"tool": t["tap-guide"], "at": tap_xy, "machine_top": MACHINE_Z_TOP_MM},
        ],
        ["pd-transgear-front-nut-03-set-screw-tap", "air_feed", {"z_top": 0.0}],
    ]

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
        "manual": manual,
        "expect": expect,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation or manual section}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc, f"Nut {key}", ctx["step"], frame["origin"], frame["axes"]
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

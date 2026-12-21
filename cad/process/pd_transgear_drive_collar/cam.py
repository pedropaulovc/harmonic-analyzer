"""FreeCAD CAM recipe for MHA-PD-22, the transgear drive collar.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The collar's sizes
come from the feature export (the outside, the pilot, the dowel holes'
centres from the bore, the supply lengths); the slug's and the body's
lengths, the parallels, the spots, the pecks, the runs past the rear face
and the feeds from ``plan.toml`` ``[parameters]`` and ``milling_cuts``; the
drill's and reamer's diameters, the speeds and the vise limits from the
shop (``shop/``). Every path is written here (``rt.custom``): straight lines
a recipe can state exactly. Typed here, because no record carries them: the
#1 centre drill's catalogue geometry (it sets the spot depth), the twist
drill's 118° point, the approach, safe and clearance heights and the vise
jaws' depth (keep-out shapes only).

Route (plan text in ``plan.toml``): the collar is turned, its bore drilled
and reamed .2510 through, its pilot and undercut cut on the lathe in one
chucking (no NC; owner ruling 2026-11-29 (#3902, operation video
2:07/3:35): the bore is MHA-PD-08's knurled press), and parted off still on
a slug of bar: the collar is too short to grip on its own (farm run
20261130T103659311Z, prechips vise_holding: a 3.67 mm grip). The slug
stands in the vise on its parted end on two parallels, gripped on
its uncut stub below the turned outside, pilot up:
pd-transgear-drive-collar-01-holes spots, drills #43 and reams the 2X .0930
dowel holes from the seat face past the rear face's place into the stub.
The lathe then parts the collar off the stub.

Work frame (G54): X0 Y0 the turned outside's axis (the 3D probe on the
outside), +X toward the dowel on the model's +Y; Z0 the seat face, +Z toward
the pilot.

Toolpath rules (owner rulings 2026-11-16): plunges at the cutting feed, real
G0 above the stock; reamers fed in and fed out.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "pd_transgear_drive_collar"
COMMENT = "MHA-PD-22 transgear drive collar"
# Programs in order, each listing its operation keys, one section per
# group (a FreeCAD Job), joined at M6 tool changes.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    (
        "pd-transgear-drive-collar-01-holes",
        (
            ("spot",),
            ("dowel_drill",),
            ("dowel_ream",),
        ),
    ),
)
# Every program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment cnc.toml cnc.vise-grip):
# cam:pd_transgear_drive_collar fails on a vise setup off the parallels the
# rule picks.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the lathe tools, the probe, the gauges and the files are
# not).
CAM_TOOLS = ("spot-1", "drill-43", "reamer-0930")
IN = 25.4
# ANSI #1 combined drill and countersink, 60° included, its pilot ground
# with a 118° point: the shop record names the set, not its geometry. Its
# 1/8 body passes beside the pilot to the dowels' spots (a #2's 3/16 body
# would reach the pilot).
CENTRE_DRILL = {
    "body_mm": 1 / 8 * IN,
    "pilot_mm": 3 / 64 * IN,
    "pilot_length_mm": 3 / 64 * IN,
    "point_deg": 60.0,
    "pilot_point_deg": 118.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# Plunges and drill R planes start this far above the seat face: real G0
# brings the tool down to it, beside the pilot.
SAFE_MM = 1.0
# Moves between cuts run this far above the pilot's front face.
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the gripped stub.
JAW_DEPTH_MM = IN
# The jaws' tops stand at least this far below the turned outside's lower
# end: they grip the uncut stub only.
JAW_TURNED_AIR_MIN_MM = 1.0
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
    op, record_cut = _op_with_cut(plan, cut)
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
    """One feed in to ``z`` and a rapid out: a spot."""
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


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The collar as the route assumes it: the outside and pilot on the model
    Z axis from the seat face at z = 0 (rearward +Z); the dowel holes
    through along Z on the Y axis, either side of the bore's axis."""
    f = features["features"]
    outer, pilot = f["outer"], f["pilot"]
    if f["seat_face"]["plane"]["value"] != 0.0:
        raise ValueError("seat_face: expected the model's z = 0 plane")
    for name in ("outer", "pilot", "bore"):
        feature = f[name]
        if feature["at"][:2] != [0.0, 0.0] or abs(feature["axis"][2]) != 1.0:
            raise ValueError(f"{name}: expected on the model Z axis")
    dowels = []
    for name in ("dowel_a", "dowel_b"):
        hole = f[name]
        if (
            hole["axis"] != [0.0, 0.0, 1.0]
            or not hole["thru"]
            or hole["at"][0] != 0.0
            or hole["offset_from"] != "bore"
            or hole["offset_axis"] != "y"
        ):
            raise ValueError(
                f"{name}: expected through along Z on the Y axis, from the bore"
            )
        # Each centre at its REF target, the hole at its reamer's size: the
        # sheet prints no band for either (the pin is the hole's gauge, the
        # wheels' trial accepts the centres).
        target = hole["offset_nominal"]
        if not math.isclose(abs(hole["at"][1]), target, abs_tol=1e-6):
            raise ValueError(f"{name}: its centre is not at its exported offset")
        dowels.append((hole["at"][1], hole["dia_ref"], target))
    if dowels[0][0] * dowels[1][0] >= 0:
        raise ValueError("dowels: expected either side of the axis")
    return {
        "outer_dia": outer["nominal_dia"],
        "pilot_max": pilot["dia"][1],
        "dowels": dowels,
        "body_supply_min": f["rear_face"]["supply_length_min"],
        "pilot_supply_min": f["pilot_face"]["supply_length_min"],
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]
    body = p["body_supply_in"] * IN
    body_min, body_max = p["body_min_in"] * IN, p["body_max_in"] * IN
    if body_min < g["body_supply_min"] - 1e-6 or not body_min <= body <= body_max:
        raise ValueError(
            "process.body_min_in..body_max_in: under the supply or around no target"
        )
    pilot_min, pilot_max = p["pilot_supply_min_in"], p["pilot_supply_max_in"]
    if (
        pilot_min * IN < g["pilot_supply_min"] - 1e-6
        or not pilot_min <= p["pilot_supply_in"] <= pilot_max
    ):
        raise ValueError(
            "process.pilot_supply_min_in..max_in: under the supply or around no target"
        )
    # The part-off is fixed from the pilot's front face: the seat face's
    # window mirrors the body's.
    part_off = p["part_off_in"]
    if not math.isclose(
        part_off, p["pilot_supply_in"] + p["body_supply_in"], abs_tol=1e-6
    ) or (
        part_off - pilot_max < p["body_min_in"] - 1e-6
        or part_off - pilot_min > p["body_max_in"] + 1e-6
    ):
        raise ValueError(
            "process.part_off_in: the seat face's window parts the body outside its window"
        )
    # The slug runs on past the collar's part-off kerf: its stub, uncut bar,
    # is what the vise and then the lathe grip.
    slug = p["slug_in"]
    if slug <= max(p["outer_run_in"], part_off + p["part_kerf_in"]):
        raise ValueError("process.slug_in: no uncut stub behind the turned length")
    bar_r = p["bar_dia_in"] * IN / 2
    pilot_top = pilot_max * IN

    # The holes print their reamer's size and no band, the centres their REF
    # targets: the pins are the holes' gauges and the wheels' trial accepts
    # the centres.
    # Tools: the drill under its reamer, the reamer the printed size, the
    # spot under the drill.
    d43 = _shop_tool(plan, shop, "drill-43")["diameter_mm"]
    r93 = _shop_tool(plan, shop, "reamer-0930")["diameter_mm"]
    dowel_ref = g["dowels"][0][1]
    if not math.isclose(r93, dowel_ref, abs_tol=1e-3):
        raise ValueError(f"reamer-0930 Ø{r93} is not the printed Ø{dowel_ref}")
    if not d43 < r93:
        raise ValueError("a drill is not under its reamer")
    for cut, dia in (("dowel drill", d43), ("dowel ream", r93)):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not its tool's Ø{dia}")
    if not math.isclose(_cut(plan, "spot", "cutter_dia_mm"), p["spot_dia_mm"], abs_tol=1e-6):
        raise ValueError("'spot' cutter_dia_mm is not process.spot_dia_mm")
    if p["spot_dia_mm"] >= d43:
        raise ValueError("the spot is not under the drill")
    spot = _spot_depth(p["spot_dia_mm"])

    # Holding: the slug on its parted end on the parallels' tops, gripped on
    # its stub; the seat face (Z0) the slug less the pilot above the parallels.
    parallels = p["parallel_height_mm"]
    grip = p["vise_jaw_height_mm"] - parallels
    limits = shop["limits"]
    if grip < limits["vise_grip_min_mm"] or grip < limits["vise_grip_fraction_min"] * slug * IN:
        raise ValueError(
            f"parallel_height_mm: a {grip:.3f} mm grip on the {slug:g} in slug is under the shop's vise limits"
        )
    seat_over_jaws = parallels + (slug - p["pilot_supply_in"]) * IN - p["vise_jaw_height_mm"]
    _agree(plan, "seat_over_jaws_mm", seat_over_jaws)
    turned = (p["outer_run_in"] - pilot_min) * IN
    if seat_over_jaws < turned + JAW_TURNED_AIR_MIN_MM:
        raise ValueError("seat_over_jaws_mm: the jaws reach the turned outside")
    jaw_top = -seat_over_jaws
    slug_bottom = -(slug - p["pilot_supply_in"]) * IN

    # Dowels: from the seat face past the rear face's place, the reamer's
    # end ream_past_mm past the longest body and the #43's full diameter
    # drill_past_mm past it, both in the stub; the reamer's flat end stays
    # above the drill's cone (the stub is solid below it).
    rear = -body_max
    dowel_ream_tip = rear - p["ream_past_mm"]
    _agree(plan, "dowel_ream_tip_mm", dowel_ream_tip)
    _agree(plan, "dowel_ream_depth_mm", -dowel_ream_tip)
    _agree(plan, "bore_ream_run_mm", p["bore_ream_run_in"] * IN)
    drill_full = rear - p["drill_past_mm"]
    dowel_drill_tip = drill_full - _point(d43)
    _agree(plan, "dowel_drill_tip_mm", dowel_drill_tip)
    import cam_nc

    if p["ream_past_mm"] <= cam_nc.ream_full_diameter_past_min_mm(plan, "reamer-0930"):
        raise ValueError(
            "the dowel reamer's full diameter does not reach the rear face (cnc.ream-full-diameter)"
        )
    cam_nc.ream_end_face_clear(
        "reamer-0930", dowel_ream_tip, drill_full, -math.inf, -math.inf
    )
    bevel = p["ream_bevel_max_in"] * IN
    if p["ream_past_mm"] <= bevel:
        raise ValueError("the dowel reamer is not full size through the body")
    if dowel_drill_tip <= slug_bottom:
        raise ValueError("a dowel drill runs out of the slug")
    for y, _dia, _target in g["dowels"]:
        if abs(y) - CENTRE_DRILL["body_mm"] / 2 <= g["pilot_max"] / 2:
            raise ValueError("the centre drill's body reaches the pilot beside a dowel")
        if abs(y) - max(d43, r93) / 2 <= g["pilot_max"] / 2:
            raise ValueError("a dowel drill reaches the pilot")
    stated = _op_with_cut(plan, "dowel drill")[0]
    depth = -drill_full
    if not math.isclose(float(stated["hole_depth_mm"]), depth, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"'dowel drill' hole_depth_mm is not {depth:.3f}")
    if stated["peck"] != {"step_mm": p["peck_43_mm"], "retract": "full"}:
        raise ValueError("'dowel drill' peck is not its process peck with full retract")
    if p["peck_43_mm"] > d43 + 1e-6:
        raise ValueError("'dowel drill' pecks over its drill's diameter")
    # Each tool's chuck stays clear over the pilot at its deepest point.
    deepest = -min(dowel_drill_tip, dowel_ream_tip)
    if p["tool_out_min_in"] * IN < deepest + pilot_top + CLEAR_MM:
        raise ValueError("process.tool_out_min_in does not reach the deepest tip")
    if p["spot_out_min_in"] * IN < spot + pilot_top + CLEAR_MM:
        raise ValueError("process.spot_out_min_in does not reach the spots")

    cuts = ("spot", "dowel drill", "dowel ream")
    speeds = {name: _setting(plan, shop, name) for name in cuts}
    for name, key in (
        ("spot", "spot_feed_per_min_mm"),
        ("dowel drill", "drill_feed_per_min_mm"),
        ("dowel ream", "ream_feed_per_min_mm"),
    ):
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

    # Frame (model point q -> axes · (q - origin)): work X the model's +Y,
    # work Z the model's -Z (up, toward the pilot, from the seat face), work
    # Y = Z × X.
    frames = {
        "top": {"origin": [0.0, 0.0, 0.0], "axes": [[0, 1, 0], [1, 0, 0], [0, 0, -1]]}
    }
    stock = ((-bar_r, bar_r), (-bar_r, bar_r), (slug_bottom, pilot_top))
    dowel_xy = [[_r(y), 0.0] for y, _dia, _band in g["dowels"]]
    clear = pilot_top + CLEAR_MM
    jobs = [
        {
            **section(
                "spot-1",
                CENTRE_DRILL["body_mm"],
                "drill",
                "spot",
                CENTRE_DRILL["point_deg"],
            ),
            "label": "spots",
            "ops": [
                [
                    "spot",
                    "spot the two dowel holes",
                    [line for xy in dowel_xy for line in _plunge(xy, -spot, clear)],
                ]
            ],
        },
        {
            **section("drill-43", d43, "drill", "dowel drill", DRILL_POINT_DEG),
            "label": "dowel drill",
            "ops": [
                [
                    "dowel_drill",
                    "drill #43 past the rear face",
                    [
                        line
                        for xy in dowel_xy
                        for line in _pecked(xy, dowel_drill_tip, p["peck_43_mm"], clear)
                    ],
                ]
            ],
        },
        {
            **section("reamer-0930", r93, "reamer", "dowel ream", None),
            "label": "dowel ream",
            "ops": [
                [
                    "dowel_ream",
                    "ream .0930 past the rear face",
                    [
                        line
                        for xy in dowel_xy
                        for line in _fed(xy, dowel_ream_tip, clear)
                    ],
                ]
            ],
        },
    ]

    # Keep-outs: the jaws across the stub, their tops jaw_top under Z0; the
    # pilot standing over the seat face (no cutter body passes within it
    # below its front face).
    half_w = p["vise_jaw_width_mm"] / 2
    boxes = [
        _box("moving jaw", (-half_w, half_w), (-bar_r - JAW_DEPTH_MM, -bar_r), jaw_top),
        _box("fixed jaw", (-half_w, half_w), (bar_r, bar_r + JAW_DEPTH_MM), jaw_top),
    ]
    circles = [
        {"name": "pilot", "centre": [0.0, 0.0], "radius": g["pilot_max"] / 2, "z_top": pilot_top}
    ]

    def hole_checks(
        centres: list[list[float]], bottom: float, radius_: float
    ) -> list[list[Any]]:
        return [
            ["holes", {"centres": centres, "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": 0.0, "open_holes": [c[:2] for c in centres]}],
            ["vertical_below_top", {"z_top": 0.0}],
            ["air_feed", {"z_top": 0.0}],
            ["keep_out", {"radius": radius_, "boxes": boxes, "circles": circles}],
        ]

    t = numbers
    name = "pd-transgear-drive-collar-01-holes"
    rpms = [speeds[cut][0] for cut in cuts]
    expect: list[list[Any]] = [
        [
            name,
            "tool_changes",
            {"z_top": pilot_top, "tools": [t[k] for k in CAM_TOOLS], "loads_first": True},
        ],
        [name, "spindle", {"rpm": [[rpm] for rpm in rpms]}],
        [name, "pauses", {"z_top": pilot_top, "count": 0}],
        [name, "depth", {"z_min": _r(dowel_drill_tip)}],
    ]
    for k, (bottom, dia) in enumerate(
        (
            (-spot, CENTRE_DRILL["body_mm"]),
            (dowel_drill_tip, d43),
            (dowel_ream_tip, r93),
        )
    ):
        expect += [
            [f"{name}@{k}", check, kwargs]
            for check, kwargs in hole_checks(dowel_xy, bottom, dia / 2)
        ]
    expect.append([f"{name}@2", "feed_out", {"z_top": 0.0}])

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
        "spot_depth": _r(-spot),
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
            doc, f"Collar {key}", ctx["step"], frame["origin"], frame["axes"]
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

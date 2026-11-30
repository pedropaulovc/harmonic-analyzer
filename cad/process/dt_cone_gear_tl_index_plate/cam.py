"""FreeCAD CAM recipe for MHA-DT-03-TL-01, the cone gear dividing head's index
plate.

One clamping on the PM-30MV: the 5 in blank of 1/4 x 5 in 6061 on a spoil
plate in the vise. ``G54`` X0 the blank's left end, Y0 the fixed jaw's face,
Z0 the blank's top (the plate's front face); the plate's centre at
(``centre_x_mm``, ``centre_y_mm``). Three programs:

- ``dt-cone-gear-tl-index-plate-01-plate``: the #1 centre drill spots all 136
  holes, the #31 drills the 132 index holes and the 15/64 the three screw
  holes and a hole at the bore's centre, through into the spoil plate; then
  the 1/4 end mill, plunged in each 15/64 hole, goes once round each
  counterbore at its depth and roughs the bore in three levels, then once
  round it at size.
- ``dt-cone-gear-tl-index-plate-02-bore-spring``: once round the bore at size
  again, run only when the bore reads under its window.
- ``dt-cone-gear-tl-index-plate-03-outline``: the OD anticlockwise in three
  levels, conventional under M3, the last lifting over four tabs.

Every path is G-code lines in the work frame (mm; the post prints inches).
"""

from __future__ import annotations

import math
from typing import Any

STEM = "dt_cone_gear_tl_index_plate"
COMMENT = "MHA-DT-03-TL-01 index plate"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    (
        "dt-cone-gear-tl-index-plate-01-plate",
        (("spots",), ("index_holes",), ("screw_holes",), ("bores",)),
    ),
    ("dt-cone-gear-tl-index-plate-02-bore-spring", ("bore_spring",)),
    ("dt-cone-gear-tl-index-plate-03-outline", ("outline",)),
)
PLATE, SPRING, OUTLINE = (name for name, _ops in PROGRAMS)
# Each file loads its own tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these.
CAM_TOOLS = ("spot", "drill-31", "drill-15-64", "em-quarter")
CIRCLES = ("holes_57", "holes_51", "holes_24")
MOUNTS = ("mount_hole_1", "mount_hole_2", "mount_hole_3")
IN = 25.4
CENTRE_DRILL = {
    "body_mm": 1 / 8 * IN,
    "pilot_mm": 3 / 64 * IN,
    "pilot_length_mm": 3 / 64 * IN,
    "point_deg": 60.0,
    "pilot_point_deg": 118.0,
}
DRILL_POINT_DEG = 118.0
# The descent starts this far above the stock top; moves between holes and
# to and from the cut run CLEAR_MM above it.
SAFE_MM = 1.0
CLEAR_MM = 5.0
# Keep-outs: each vise jaw's depth away from the blank it grips.
JAW_DEPTH_MM = IN
# The OD's elements: four quarter circles (minor arcs for the outline check),
# the posted path within this of its offset.
OUTLINE_TOL_MM = 0.05
# The cutter's edge stays this far inside every edge of the blank.
MARGIN_MIN_MM = 5.0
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
        key = value.removeprefix("{{process.").removesuffix("}}")
        if key == value or key not in plan["parameters"]:
            raise ValueError(f"{what}: {value!r} is not a process parameter")
        return float(plan["parameters"][key])
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _setting(plan: dict[str, Any], shop: dict[str, Any], cut: str) -> dict[str, Any]:
    op, _cut_table = _op_with_cut(plan, cut)
    return shop["settings"][op["settings"]]


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places, mm)."""
    return round(value + 0.0, 3)


def _xy(x: float, y: float) -> str:
    return f"X{_r(x):.3f} Y{_r(y):.3f}"


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _feed_text(setting: dict[str, Any]) -> float:
    """A drill setting's literal ``"<n> in/min"`` feed in mm/min."""
    value, unit = setting["feed"].split()[:2]
    if unit != "in/min":
        raise ValueError(f"setting feed {setting['feed']!r} is not in in/min")
    return float(value) * IN


def _spot_depth(dia: float) -> float:
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(f"spot Ø{dia:.3f} is not on the centre drill's countersink")
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _drill_all(xys: list[tuple[float, float]], z: float, clear: float) -> list[str]:
    """One straight feed to ``z`` at each XY, out by rapid (no peck)."""
    clear, r_plane = _r(clear), _r(SAFE_MM)
    lines: list[str] = []
    for xy in xys:
        lines += [
            f"G0 Z{clear:.3f}",
            f"G0 {_xy(*xy)}",
            f"G0 Z{r_plane:.3f}",
            f"G1 Z{_r(z):.3f} F{{feed}}",
            f"G0 Z{r_plane:.3f}",
        ]
    return lines + [f"G0 Z{clear:.3f}"]


def _round(centre: tuple[float, float], r: float, z: float) -> list[str]:
    """Out from ``centre`` to radius ``r`` (toward +X), once round clockwise
    (G2: the wall outside the cutter, conventional under M3), back in."""
    cx, cy = centre
    return [
        f"G1 {_xy(cx + r, cy)} Z{_r(z):.3f} F{{feed}}",
        f"G2 {_xy(cx + r, cy)} I{_r(-r):.3f} J0.000",
        f"G1 {_xy(cx, cy)}",
    ]


def _pocket(
    centre: tuple[float, float],
    levels: list[float],
    radii: list[float],
    finish: float | None,
    clear: float,
) -> list[str]:
    """Plunge at ``centre`` (in its 15/64 hole) to each level and go round at
    each of ``radii``; then, at the last level, once round at ``finish``."""
    lines = [f"G0 Z{_r(clear):.3f}", f"G0 {_xy(*centre)}", f"G0 Z{_r(SAFE_MM):.3f}"]
    for z in levels:
        lines.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
        for r in radii:
            lines += _round(centre, r, z)
    if finish is not None:
        lines += _round(centre, finish, levels[-1])
    return lines + [f"G0 Z{_r(clear):.3f}"]


def _on_circle(
    centre: tuple[float, float], r: float, deg: float
) -> tuple[float, float]:
    a = math.radians(deg)
    return (centre[0] + r * math.cos(a), centre[1] + r * math.sin(a))


def _arc_g3(
    start: tuple[float, float], end: tuple[float, float], centre: tuple[float, float]
) -> str:
    i, j = centre[0] - start[0], centre[1] - start[1]
    return f"G3 {_xy(*end)} I{_r(i):.3f} J{_r(j):.3f}"


def _outline(
    centre: tuple[float, float],
    r: float,
    start_deg: float,
    levels: list[float],
    tab_degs: tuple[float, ...],
    hop_deg: float,
    tab_top: float,
    clear: float,
) -> list[str]:
    """The OD anticlockwise at radius ``r`` from ``start_deg``, each level a
    full turn in arcs under 180°; below ``tab_top`` each tab is hopped at
    exactly its top from ``hop_deg`` before it to ``hop_deg`` after."""
    start = _on_circle(centre, r, start_deg)
    lines = [f"G0 Z{_r(clear):.3f}", f"G0 {_xy(*start)}", f"G0 Z{_r(SAFE_MM):.3f}"]
    for z in levels:
        lines.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
        stops: list[tuple[float, str]] = []
        for tab in tab_degs:
            a = (tab - start_deg) % 360
            if z < tab_top:
                stops += [(a - hop_deg, "rise"), (a + hop_deg, "drop")]
            else:
                stops.append((a, "pass"))
        stops.append((360.0, "end"))
        here = start
        swept = 0.0
        for at, what in sorted(stops):
            while at - swept > 1e-9:
                step = min(at - swept, 90.0)
                swept += step
                end = _on_circle(centre, r, start_deg + swept)
                lines.append(_arc_g3(here, end, centre) + " F{feed}")
                here = end
            if what == "rise":
                lines.append(f"G1 Z{_r(tab_top):.3f} F{{feed}}")
            elif what == "drop":
                lines.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
            # The hop: the arc to the next stop runs at the tab's top.
    return lines + [f"G0 Z{_r(clear):.3f}"]


def _tab_box(
    centre: tuple[float, float], r_outline: float, r_path: float, deg: float, half: float
) -> dict[str, Any]:
    """The axis-aligned box over the tab at ``deg`` (a multiple of 90°): ``half``
    either side of its centre line along the path, from inside the outline to
    beyond the path."""
    lo, hi = r_outline - 2.0, r_path + 2.0
    cx, cy = centre
    if deg % 180 == 0:
        sign = 1 if deg % 360 == 0 else -1
        xs = sorted((cx + sign * lo, cx + sign * hi))
        return {"x": [_r(xs[0]), _r(xs[1])], "y": [_r(cy - half), _r(cy + half)]}
    sign = 1 if deg % 360 == 90 else -1
    ys = sorted((cy + sign * lo, cy + sign * hi))
    return {"x": [_r(cx - half), _r(cx + half)], "y": [_r(ys[0]), _r(ys[1])]}


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    f = features["features"]
    p = plan["parameters"]

    # The model: back face Z0, front face at T, every hole along -Z from it.
    if f["back_face"]["plane"] != {"frame": "model", "axis": "z", "value": 0.0}:
        raise ValueError("back_face: expected the model's Z0")
    front = f["front_face"]
    t = front["plane"]["value"]
    t_min, t_max = front["thickness"]
    _agree(plan, "thickness_min_mm", t_min)
    _agree(plan, "thickness_max_mm", t_max)
    centre_model = (0.0, 0.0)
    for key in ("outside", "bore"):
        if f[key]["at"][:2] != list(centre_model):
            raise ValueError(f"{key}: not on the model's Z axis")
    od_lo, od_hi = f["outside"]["dia"]
    r_outline = (od_lo + od_hi) / 4
    bore = f["bore"]

    # Work frame: the model's front face at Z0, its axis at the plate's centre.
    c = (p["centre_x_mm"], p["centre_y_mm"])

    def work(x: float, y: float) -> tuple[float, float]:
        return (c[0] + x, c[1] + y)

    circles: list[list[tuple[float, float]]] = []
    for key in CIRCLES:
        h = f[key]
        if h["axis"] != [0.0, 0.0, -1.0] or not h.get("thru") or h["at"][2] != t:
            raise ValueError(f"{key} is not drilled through from the front face")
        n, rr = int(h["count"]), h["circle_dia_nominal"] / 2
        if not math.isclose(math.hypot(*h["at"][:2]), rr, abs_tol=1e-6):
            raise ValueError(f"{key}: its seed hole is off its circle")
        seed = math.degrees(math.atan2(h["at"][1], h["at"][0]))
        circles.append(
            [work(*_on_circle(centre_model, rr, seed + 360.0 * k / n)) for k in range(n)]
        )
    index_xy = [xy for circle in circles for xy in circle]
    mounts = []
    for key in MOUNTS:
        h = f[key]
        if h["axis"] != [0.0, 0.0, -1.0] or not h.get("thru") or h["at"][2] != t:
            raise ValueError(f"{key} is not drilled through from the front face")
        mounts.append(work(h["at"][0], h["at"][1]))
    bore_c = work(*centre_model)
    screw_xy = [*mounts, bore_c]
    all_xy = [*index_xy, *screw_xy]

    # Tools against the drawing's bands.
    spot = CENTRE_DRILL["body_mm"]
    d31 = _shop_tool(plan, shop, "drill-31")["diameter_mm"]
    d1564 = _shop_tool(plan, shop, "drill-15-64")["diameter_mm"]
    em = _shop_tool(plan, shop, "em-quarter")["diameter_mm"]
    r_em = em / 2
    for key in CIRCLES:
        lo, hi = f[key]["dia"]
        if not lo - 1e-3 <= d31 <= hi:
            raise ValueError(f"#31 Ø{d31} outside {key}'s band {f[key]['dia']}")
    for key in MOUNTS:
        lo, hi = f[key]["dia"]
        if not lo - 1e-3 <= d1564 <= hi:
            raise ValueError(f"15/64 Ø{d1564} outside {key}'s band {f[key]['dia']}")
    if not d1564 < em:
        raise ValueError("the end mill does not plunge in the 15/64 hole's ring alone")
    for name, dia in (
        ("index holes", d31),
        ("screw holes", d1564),
        ("counterbores", em),
        ("bore", em),
        ("bore spring", em),
        ("outline", em),
    ):
        if not math.isclose(_cut(plan, name, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{name}' cutter_dia_mm is not its tool's Ø{dia}")
    if not math.isclose(_cut(plan, "spots", "cutter_dia_mm"), p["spot_dia_mm"]):
        raise ValueError("'spots' cutter_dia_mm is not process.spot_dia_mm")
    if not p["spot_dia_mm"] < d31:
        raise ValueError("the spot is not under the #31")

    # Depths, Z0 the blank's top: spots on the countersink; each drill's full
    # diameter drill_past_mm under the thickest bar's underside.
    spot_z = -_spot_depth(p["spot_dia_mm"])
    _agree(plan, "spot_z_mm", spot_z)
    tip31 = -(t_max + p["drill_past_mm"] + _point(d31))
    tip1564 = -(t_max + p["drill_past_mm"] + _point(d1564))
    _agree(plan, "drill_31_tip_mm", tip31)
    _agree(plan, "drill_15_64_tip_mm", tip1564)
    if -tip1564 - t_min > p["spoil_thickness_mm"] / 2:
        raise ValueError("the 15/64 runs more than half into the spoil plate")

    # The end mill's levels: level_count equal ones to cut_bottom_mm, past the
    # thickest underside, each at most .4 x D deep.
    levels = [
        -p["level_depth_mm"] * (k + 1) for k in range(int(p["level_count"]))
    ]
    bottom = levels[-1]
    _agree(plan, "cut_bottom_mm", bottom)
    if not -bottom > t_max:
        raise ValueError("the last level does not pass the thickest underside")
    if p["level_depth_mm"] > 0.4 * em:
        raise ValueError("a level deeper than .4 x D")
    # The collet's nose above the jaw tops at the deepest level.
    if p["em_projection_min_mm"] < -bottom + p["jaw_top_over_blank_max_mm"] + 3.0:
        raise ValueError("the collet's nose reaches the jaw tops")

    # Counterbores: depth band's middle, Ø band's middle, from the front face.
    cb = f["counterbores"]
    cb_z = -sum(cb["depth"]) / 2
    _agree(plan, "cbore_floor_z_mm", cb_z)
    cb_r = sum(cb["dia"]) / 4 - r_em
    _agree(plan, "cbore_path_r_mm", cb_r)
    if not cb_r > 0:
        raise ValueError("the counterbore is not larger than the end mill")
    if cb.get("depth_from") != "front_face":
        raise ValueError("the counterbores' depth is not from the front face")

    # The bore: the spec's window over the hub (the plan's), aimed in its
    # lower half; roughing radii under the finish.
    if not math.isclose(bore["mate_dia_nominal"], p["bore_min_mm"] - 0.0635, abs_tol=1e-3):
        raise ValueError("the bore window does not start .0025 over the hub")
    if not p["bore_min_mm"] < p["bore_aim_mm"] < p["bore_max_mm"]:
        raise ValueError("the bore's aim is outside its window")
    bore_r = p["bore_aim_mm"] / 2 - r_em
    _agree(plan, "bore_finish_r_mm", bore_r)
    _agree(plan, "bore_rough_r2_mm", bore_r - 0.254)
    r1 = p["bore_rough_r1_mm"]
    if not r1 - r_em < d1564 / 2:
        raise ValueError("the first bore pass leaves a ring round the centre hole")
    if not r1 + r_em > p["bore_rough_r2_mm"] - r_em:
        raise ValueError("the two bore passes leave a ring between them")
    if not r_em * 2 * 0.5 <= p["bore_rough_r2_mm"] - r1 <= em:
        raise ValueError("the bore's step-over is outside .5-1 x D")

    # The OD on tabs.
    r_path = r_outline + r_em
    _agree(plan, "outline_path_r_mm", r_path)
    _agree(plan, "tab_top_z_mm", p["tab_top_z_mm"])
    _agree(plan, "tab_thickness_min_mm", p["tab_top_z_mm"] + t_min)
    _agree(plan, "tab_thickness_max_mm", p["tab_top_z_mm"] + t_max)
    if not levels[-2] > p["tab_top_z_mm"] > levels[-1]:
        raise ValueError("the tabs are not cut on the last level alone")
    half = p["tab_width_mm"] / 2 + r_em
    hop_deg = math.degrees(math.asin(half / r_path))
    tab_degs = (0.0, 90.0, 180.0, 270.0)
    # The cutter stays inside the blank by MARGIN_MIN_MM on every edge.
    reach = r_path + r_em
    margins = {
        "left end": c[0] - reach,
        "right end": p["blank_length_min_mm"] + c[0] - p["blank_length_mm"] - reach,
        "fixed jaw": -c[1] - reach,
        "moving jaw": p["blank_width_mm"] + c[1] - reach,
    }
    tight = min(margins, key=margins.get)
    if margins[tight] < MARGIN_MIN_MM:
        raise ValueError(f"the OD's cutter passes {margins[tight]:.2f} from the {tight}")
    _agree(plan, "blank_length_mm", p["blank_length_in"] * IN)

    # The stack in the vise: jaw tops over the spoil plate and the blank.
    support = p["parallel_height_mm"] + p["spoil_thickness_mm"]
    _agree(plan, "support_height_mm", support)
    jaw = p["vise_jaw_height_mm"] - support
    _agree(plan, "jaw_top_over_spoil_mm", jaw)
    _agree(plan, "jaw_top_over_blank_min_mm", jaw - t_max)
    _agree(plan, "jaw_top_over_blank_max_mm", jaw - t_min)
    gap = (p["blank_width_mm"] - p["spoil_width_max_mm"]) / 2
    if not 0 < gap < p["parallel_thickness_mm"] - 1.0:
        raise ValueError("the spoil plate does not sit 1 mm or more on each parallel")

    # Speeds: the shop's settings.
    for name, key in (
        ("spots", "spot_feed_per_min_mm"),
        ("index holes", "drill_31_feed_per_min_mm"),
        ("screw holes", "drill_15_64_feed_per_min_mm"),
    ):
        setting = _setting(plan, shop, name)
        if setting["rpm"] != p["rpm"]:
            raise ValueError(f"'{name}' setting rpm is not process.rpm")
        _agree(plan, key, _feed_text(setting))
    em_setting = _setting(plan, shop, "outline")
    for name in ("counterbores", "bore", "bore spring"):
        if _setting(plan, shop, name) is not em_setting:
            raise ValueError(f"'{name}' runs on another setting than the outline")
    if em_setting["tool"] != "endmill-carbide-3fl-1-4" or em_setting["rpm"] != p["rpm"]:
        raise ValueError("the end mill's setting is not the 1/4 end mill's at process.rpm")
    em_feed = em_setting["rpm"] * em_setting["flutes"] * em_setting["chip_load_mm_per_tooth"]
    _agree(plan, "em_feed_per_min_mm", em_feed)
    rpm = float(p["rpm"])
    plunge = p["plunge_feed_per_min_mm"]

    names = {t_["id"]: t_["name"] for t_ in plan["tools"]}
    numbers = {
        t_["id"]: k
        for k, t_ in enumerate((t_ for t_ in plan["tools"] if t_["id"] in CAM_TOOLS), 1)
    }
    if missing := sorted(set(CAM_TOOLS) - set(numbers)):
        raise ValueError(f"plan tools lack {missing}")

    clear = CLEAR_MM
    frames = {
        "plate": {
            "origin": [c[0], c[1], -t],
            "axes": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        }
    }
    stock = ((0.0, p["blank_length_mm"]), (-p["blank_width_mm"], 0.0), (-t, 0.0))

    bores = []
    for xy in mounts:
        bores += _pocket(xy, [cb_z], [cb_r], None, clear)
    bores += _pocket(bore_c, levels, [r1, p["bore_rough_r2_mm"]], bore_r, clear)
    spring = _pocket(bore_c, [bottom], [], bore_r, clear)
    outline = _outline(
        c, r_path, 45.0, levels, tab_degs, hop_deg, p["tab_top_z_mm"], clear
    )

    def job(key, label, tool, dia, shape, feed, plunge_, lines, **extra):
        return {
            "tool": tool,
            "dia": dia,
            "shape": shape,
            "flutes": extra.get("flutes"),
            "tip_angle": extra.get("tip_angle"),
            "rpm": rpm,
            "feed": feed,
            "plunge": plunge_,
            "frame": "plate",
            "label": label,
            "stock": stock,
            "ops": [[key, label, lines]],
        }

    sp_feed = p["spot_feed_per_min_mm"]
    d31_feed = p["drill_31_feed_per_min_mm"]
    d1564_feed = p["drill_15_64_feed_per_min_mm"]
    jobs = [
        job("spots", "spot 136 holes", "spot", spot, "drill", sp_feed, sp_feed,
            _drill_all(all_xy, spot_z, clear), tip_angle=CENTRE_DRILL["point_deg"]),
        job("index_holes", "drill 132 index holes #31", "drill-31", d31, "drill",
            d31_feed, d31_feed, _drill_all(index_xy, tip31, clear),
            tip_angle=DRILL_POINT_DEG),
        job("screw_holes", "drill 3 screw holes and the bore's centre 15/64",
            "drill-15-64", d1564, "drill", d1564_feed, d1564_feed,
            _drill_all(screw_xy, tip1564, clear), tip_angle=DRILL_POINT_DEG),
        job("bores", "counterbores and bore", "em-quarter", em, "endmill", em_feed,
            plunge, bores, flutes=3),
        job("bore_spring", "bore spring pass", "em-quarter", em, "endmill", em_feed,
            plunge, spring, flutes=3),
        job("outline", "OD on four tabs", "em-quarter", em, "endmill", em_feed,
            plunge, outline, flutes=3),
    ]

    # Keep-outs: the jaws, the blank's width apart, standing up to the
    # thinnest bar's jaw top above Z0.
    jaw_top = p["jaw_top_over_blank_max_mm"]
    span = (c[0] - p["vise_jaw_width_mm"] / 2, c[0] + p["vise_jaw_width_mm"] / 2)
    jaws = [
        _box("fixed jaw", span, (0.0, JAW_DEPTH_MM), jaw_top),
        _box("moving jaw", span, (-p["blank_width_mm"] - JAW_DEPTH_MM, -p["blank_width_mm"]), jaw_top),
    ]
    tn = numbers
    em_t = tn["em-quarter"]
    index_c = [[_r(x), _r(y)] for x, y in index_xy]
    screw_c = [[_r(x), _r(y)] for x, y in screw_xy]
    all_c = [*index_c, *screw_c]

    def ring(centre, r, n=8):
        return [[_r(x), _r(y)] for x, y in (_on_circle(centre, r, 360.0 * k / n) for k in range(n))]

    cb_points = [pt for xy in mounts for pt in [[_r(xy[0]), _r(xy[1])], *ring(xy, cb_r + r_em - 0.01)]]
    bore_points = [
        [_r(bore_c[0]), _r(bore_c[1])],
        *ring(bore_c, 5.0),
        *ring(bore_c, 8.5),
        *ring(bore_c, bore_r + r_em - 0.01, 16),
    ]
    elements = []
    for k in range(4):
        a0, a1 = 90.0 * k, 90.0 * (k + 1)
        elements.append(
            {
                "kind": "arc",
                "name": f"OD quarter {k + 1}",
                "start": [_r(v) for v in _on_circle(c, r_outline, a0)],
                "end": [_r(v) for v in _on_circle(c, r_outline, a1)],
                "centre": [_r(c[0]), _r(c[1])],
                "radius": r_outline,
                "tol": OUTLINE_TOL_MM,
            }
        )
    tabs = [
        {
            "name": f"tab at {deg:g} deg",
            **_tab_box(c, r_outline, r_path, deg, half),
            "top": _r(p["tab_top_z_mm"]),
            "floor": _r(-t_max),
            "thickness": p["tab_thickness_max_mm"],
        }
        for deg in tab_degs
    ]
    expect: list[list[Any]] = [
        [PLATE, "tool_changes", {"z_top": jaw_top, "tools": [tn["spot"], tn["drill-31"], tn["drill-15-64"], em_t], "loads_first": True}],
        [PLATE, "spindle", {"rpm": [[rpm], [rpm], [rpm], [rpm]]}],
        [PLATE, "pauses", {"z_top": jaw_top, "count": 0}],
        [PLATE, "depth", {"z_min": _r(tip1564)}],
        [PLATE, "keep_out", {"radius": r_em, "boxes": jaws}],
        [f"{PLATE}@0", "holes", {"centres": all_c, "z_bottom": _r(spot_z)}],
        [f"{PLATE}@0", "rapids_clear", {"z_top": 0.0}],
        [f"{PLATE}@0", "vertical_below_top", {"z_top": 0.0}],
        [f"{PLATE}@0", "air_feed", {"z_top": 0.0}],
        [f"{PLATE}@1", "holes", {"centres": index_c, "z_bottom": _r(tip31)}],
        [f"{PLATE}@1", "rapids_clear", {"z_top": 0.0}],
        [f"{PLATE}@1", "vertical_below_top", {"z_top": 0.0}],
        [f"{PLATE}@1", "air_feed", {"z_top": 0.0}],
        [f"{PLATE}@2", "holes", {"centres": screw_c, "z_bottom": _r(tip1564)}],
        [f"{PLATE}@2", "rapids_clear", {"z_top": 0.0}],
        [f"{PLATE}@2", "vertical_below_top", {"z_top": 0.0}],
        [f"{PLATE}@2", "air_feed", {"z_top": 0.0}],
        [f"{PLATE}@3", "rapids_clear", {"z_top": 0.0}],
        [f"{PLATE}@3", "air_feed", {"z_top": 0.0}],
        [f"{PLATE}@3", "depth", {"z_min": _r(bottom)}],
        [f"{PLATE}@3", "arcs", {"z_top": 0.0, "centres": screw_c, "part": "outside", "cut": "conventional"}],
        [f"{PLATE}@3", "cleared", {"points": cb_points, "radius": r_em, "z": _r(cb_z)}],
        [f"{PLATE}@3", "cleared", {"points": bore_points, "radius": r_em, "z": _r(bottom)}],
        [SPRING, "tool_changes", {"z_top": jaw_top, "tools": [em_t], "loads_first": True}],
        [SPRING, "spindle", {"rpm": [[rpm]]}],
        [SPRING, "pauses", {"z_top": jaw_top, "count": 0}],
        [SPRING, "depth", {"z_min": _r(bottom)}],
        [SPRING, "rapids_clear", {"z_top": 0.0}],
        [SPRING, "air_feed", {"z_top": 0.0}],
        [SPRING, "arcs", {"z_top": 0.0, "centres": [screw_c[-1]], "part": "outside", "cut": "conventional"}],
        [SPRING, "keep_out", {"radius": r_em, "boxes": jaws}],
        [OUTLINE, "tool_changes", {"z_top": jaw_top, "tools": [em_t], "loads_first": True}],
        [OUTLINE, "spindle", {"rpm": [[rpm]]}],
        [OUTLINE, "pauses", {"z_top": jaw_top, "count": 0}],
        [OUTLINE, "depth", {"z_min": _r(bottom)}],
        [OUTLINE, "rapids_clear", {"z_top": 0.0}],
        [OUTLINE, "air_feed", {"z_top": 0.0}],
        [OUTLINE, "keep_out", {"radius": r_em, "boxes": jaws}],
        [
            OUTLINE,
            "outline",
            {
                "elements": elements,
                "z_top": 0.0,
                "passes": [{"offset": r_em, "levels": [_r(z) for z in levels]}],
                "tabs": tabs,
                "cut": "conventional",
                "part": "left",
            },
        ],
    ]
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
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``; returns
    {"ops": {operation key: operation}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc, f"Index plate {key}", ctx["step"], frame["origin"], frame["axes"]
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
            flutes=section.get("flutes"),
            tip_angle=section.get("tip_angle"),
        )
        for key, label, lines in section["ops"]:
            ops[key] = rt.custom(target, tc, label, lines)
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}


# The as-machined report (``cad/scripts/_as_machined.py``) only reports: it
# never fails the task.
AS_MACHINED_MODE = "report"


def as_machined(ctx: dict[str, Any], inputs: Any) -> dict[str, Any]:
    """The sawn blank in the vise, its top at Z0, the bar's thickness at the
    drawing's band (the plate keeps it). Expected: the four tabs the OD
    leaves standing (sawn off at the bench). The spring pass runs only on a
    small bore and cuts what -01- already cut."""
    f = inputs.features["features"]
    lo, hi = f["front_face"]["thickness"]
    nominal = f["front_face"]["thickness_nominal"]
    x, y, _z = ctx["jobs"][0]["stock"]
    p_r = None
    for program, check, kwargs in ctx["expect"]:
        if check == "outline":
            p_r = kwargs
    assert p_r is not None
    expected = []
    for tab in p_r["tabs"]:
        expected.append(
            {
                "name": tab["name"],
                "kind": "left",
                "within": [list(tab["x"]), list(tab["y"]), [-hi - 0.01, tab["top"] + 0.01]],
                "reason": "the OD's last level lifts over the tab; the bench saws it and files the stub flush",
            }
        )
    return {
        "parts": {
            "": {
                "blank": {
                    "frame": "plate",
                    "box": [list(x), list(y), [-nominal, 0.0]],
                    "length": {"axis": "z", "keep": "max", "mm": {"nominal": nominal, "min": lo, "max": hi}},
                },
                "expected": expected,
            }
        },
        "skip": {SPRING: "run only on a bore read under its window; it retraces -01-'s last pass"},
    }

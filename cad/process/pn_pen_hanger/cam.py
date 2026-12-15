"""FreeCAD CAM recipe for MHA-PN-02, the pen hanger.

Two CNC programs:
- ``pn-pen-hanger-01-strap``: spot and drill 2x #29 (#4 free-fit clearance) screw
  holes and 2x 1/16 alignment pin pilot holes on the 1/8 x 1-1/2 in 1018 CF flat
  blank, then mill the tapered strap outline on 14 tabs.  (The 2x 1/16 pilot
  holes guide match-drilling MHA-MG-08 at assembly before opening to #52; they
  declare ``final_dia_made_at = "assembly"``.)
- ``pn-pen-hanger-02-slots``: after the one-piece bent .063 C260 brass U-guide
  bracket is bonded to the strap front and cured 24 h, cut both aligned pen-rod
  slots through both brass flanges in one clamping.
"""

from __future__ import annotations

import math
from typing import Any

STEM = "pn_pen_hanger"
COMMENT = "MHA-PN-02 pen hanger"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    (
        "pn-pen-hanger-01-strap",
        (("strap_spot",), ("strap_drill",), ("strap_pin_drill",), ("strap_outline",)),
    ),
    ("pn-pen-hanger-02-slots", ("slots",)),
)
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cnc.toml cnc.vise-grip): cam_nc fails the task on a vise
# setup off the rule's parallel. Neither file mills near a jaw today (its
# report: no cut at the jaws), so nothing is judged until one does.
ENFORCE_GRIP = True
CAM_TOOLS = ("spot", "drill-29", "drill-1-16", "em-eighth")
IN = 25.4
CENTRE_DRILL = {
    "body_mm": 1 / 8 * IN,
    "pilot_mm": 3 / 64 * IN,
    "pilot_length_mm": 3 / 64 * IN,
    "point_deg": 60.0,
    "pilot_point_deg": 118.0,
}
DRILL_POINT_DEG = 118.0
SAFE_MM = 1.0
CLEAR_MM = 5.0
PECK_REENTRY_MM = 0.5
JAW_DEPTH_MM = IN
CLEARANCE_MM = 1.5
OUTLINE_TOL_MM = 0.05
STRIP_MIN_MM = 4.5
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
    if isinstance(value, str):
        key = value.removeprefix("{{process.").removesuffix("}}")
        if key == value or key not in plan["parameters"]:
            raise ValueError(f"{what}: {value!r} is not a process parameter")
        return float(plan["parameters"][key])
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    return round(value + 0.0, 3)


def _xy(x: float, y: float) -> str:
    return f"X{_r(x):.3f} Y{_r(y):.3f}"


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(f"spot Ø{dia:.3f} is not on the centre drill's countersink")
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _spot_all(
    xys: list[tuple[float, float]], top: float, z: float, clear: float
) -> list[str]:
    clear, r_plane = _r(clear), _r(top + SAFE_MM)
    lines: list[str] = []
    for xy in xys:
        lines += [
            f"G0 Z{clear:.3f}",
            f"G0 {_xy(*xy)}",
            f"G0 Z{r_plane:.3f}",
            f"G1 Z{_r(z):.3f} F{{feed}}",
            f"G0 Z{r_plane:.3f}",
            f"G0 Z{clear:.3f}",
        ]
    return lines


def _pecked_all(
    xys: list[tuple[float, float]], top: float, tip: float, peck: float, clear: float
) -> list[str]:
    clear, r_plane = _r(clear), _r(top + SAFE_MM)
    depths = []
    depth = top
    while depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(_r(depth))
    depths.append(_r(tip))
    lines: list[str] = []
    for xy in xys:
        lines += [f"G0 Z{clear:.3f}", f"G0 {_xy(*xy)}", f"G0 Z{r_plane:.3f}"]
        previous = None
        for z in depths:
            if previous is not None:
                lines += [
                    f"G0 Z{r_plane:.3f}",
                    f"G0 Z{_r(previous + PECK_REENTRY_MM):.3f}",
                ]
            lines.append(f"G1 Z{z:.3f} F{{feed}}")
            previous = z
        lines += [f"G0 Z{r_plane:.3f}", f"G0 Z{clear:.3f}"]
    return lines


def _normal(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    return (dy / length, -dx / length)


def _shift(
    p: tuple[float, float], n: tuple[float, float], r: float
) -> tuple[float, float]:
    return (p[0] + n[0] * r, p[1] + n[1] * r)


def _elements(corners: list[tuple[float, float]], name: str) -> list[dict[str, Any]]:
    return [
        {
            "name": f"{name} side {k + 1}",
            "start": a,
            "end": b,
            "tol": OUTLINE_TOL_MM,
        }
        for k, (a, b) in enumerate(zip(corners, corners[1:] + corners[:1]))
    ]


def _tab_box(
    corners: list[tuple[float, float]], side: int, x: float, r: float, width: float
) -> dict[str, Any]:
    a, b = corners[side], corners[(side + 1) % len(corners)]
    n = _normal(a, b)
    half = width / 2 + r

    def on_side(at: float) -> float:
        return a[1] + (at - a[0]) * (b[1] - a[1]) / (b[0] - a[0])

    ys = [on_side(x - half), on_side(x + half)]
    lo, hi = min(ys), max(ys)
    if n[1] > 0:
        y = (lo - 0.5, hi + r + 0.5)
    else:
        y = (lo - r - 0.5, hi + 0.5)
    return {"x": [x - half, x + half], "y": [y[0], y[1]]}


def _straight(
    a: tuple[float, float],
    b: tuple[float, float],
    z: float,
    boxes: list[dict[str, Any]],
) -> list[str]:
    lines: list[str] = []
    if not math.isclose(a[0], b[0], abs_tol=1e-9):
        lo, hi = sorted((a[0], b[0]))

        def y_at(x: float) -> float:
            return a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0])

        crossing = [
            box
            for box in boxes
            if z < box["top"] - 1e-6
            and lo <= box["x"][0]
            and box["x"][1] <= hi
            and box["y"][0] <= y_at(box["x"][0]) <= box["y"][1]
        ]
        forward = b[0] > a[0]
        crossing.sort(key=lambda box: box["x"][0] if forward else -box["x"][1])
        for box in crossing:
            x0, x1 = (
                (box["x"][0], box["x"][1]) if forward else (box["x"][1], box["x"][0])
            )
            lines += [
                f"G1 {_xy(x0, y_at(x0))} F{{feed}}",
                f"G1 Z{_r(box['top']):.3f} F{{feed}}",
                f"G1 {_xy(x1, y_at(x1))} F{{feed}}",
                f"G1 Z{_r(z):.3f} F{{plunge}}",
            ]
    return lines + [f"G1 {_xy(*b)} F{{feed}}"]


def _arc_g3(
    start: tuple[float, float], end: tuple[float, float], centre: tuple[float, float]
) -> str:
    i, j = centre[0] - start[0], centre[1] - start[1]
    return f"G3 {_xy(*end)} I{_r(i):.3f} J{_r(j):.3f}"


def _laps(
    corners: list[tuple[float, float]],
    r: float,
    start_side: int,
    levels: list[float],
    top: float,
    boxes: list[dict[str, Any]],
    clear: float,
) -> list[str]:
    n = len(corners)
    sides = [(corners[k], corners[(k + 1) % n]) for k in range(n)]
    normals = [_normal(a, b) for a, b in sides]
    a, b = sides[start_side]
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    start = _shift(mid, normals[start_side], r)
    lines = [
        f"G0 Z{_r(clear):.3f}",
        f"G0 {_xy(*start)}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
    ]
    for z in levels:
        lines.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
        here = start
        for step in range(n + 1):
            k = (start_side + step) % n
            a, b = sides[k]
            if step == n:
                lines += _straight(here, start, z, boxes)
                break
            end = _shift(b, normals[k], r)
            lines += _straight(here, end, z, boxes)
            following = normals[(k + 1) % n]
            here = _shift(b, following, r)
            lines.append(_arc_g3(end, here, b))
    return lines + [f"G0 Z{_r(clear):.3f}"]


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    f = features["features"]
    edges = f["strap_edges"]
    corners = {
        key: (edges[f"{key}_at"][0], edges[f"{key}_at"][1])
        for key in ("outer_top", "inner_top", "inner_foot", "outer_foot")
    }
    top_y, foot_y = f["top_end"]["plane"]["value"], f["foot"]["plane"]["value"]
    if f["top_end"]["plane"]["axis"] != "y" or f["foot"]["plane"]["axis"] != "y":
        raise ValueError("the strap's ends are not Y planes")
    back, front = f["strap_back"]["plane"]["value"], f["strap_front"]["plane"]["value"]
    if back != 0.0 or not front < back:
        raise ValueError("the strap's back face is not Z0 with the front at -Z")
    holes = []
    hole_band = None
    for key in ("screw_hole_1", "screw_hole_2"):
        h = f[key]
        if h["axis"] != [0.0, 0.0, -1.0] or not h.get("thru"):
            raise ValueError(f"{key} is not a through hole along Z")
        holes.append((h["at"][0], h["at"][1]))
        hole_band = h["dia"]
    pin_holes = []
    pin_pilot_band = None
    for key in ("pin_hole_1", "pin_hole_2"):
        h = f[key]
        if h["axis"] != [0.0, 0.0, -1.0] or not h.get("thru"):
            raise ValueError(f"{key} is not a through hole along Z")
        if h.get("final_dia_made_at") != "assembly":
            raise ValueError(f"{key} must declare final_dia_made_at='assembly'")
        pin_holes.append((h["at"][0], h["at"][1]))
        pin_pilot_band = h["pilot_dia"]
    plates, slots = f["guide_plates"], f["slots"]
    foot_w = corners["outer_foot"][0] - corners["inner_foot"][0]
    if not math.isclose(plates["width_nominal"], foot_w):
        raise ValueError("the U-guide is not the foot's width")
    if not math.isclose(corners["outer_foot"][0] + corners["inner_foot"][0], 0.0):
        raise ValueError("the foot is not centred on X0")
    if slots["centre_x"] != 0.0:
        raise ValueError("the slots are off the U-guide's centre")
    lower_y, upper_y = plates["plate_ys"]
    t_sheet = plates["thickness_as_supplied"]
    if not math.isclose(lower_y, foot_y):
        raise ValueError("the lower flange is not flush with the strap's foot")
    if not math.isclose(upper_y + t_sheet, top_y - plates["upper_drop_nominal"]):
        raise ValueError("the upper flange's drop disagrees with its station")
    if not math.isclose(plates["extent_z"][0], front - plates["reach_nominal"]):
        raise ValueError("the U-guide reach is not measured from the strap's front")
    return {
        "corners": corners,
        "rise": top_y - foot_y,
        "t": back - front,
        "t_band": f["strap_front"]["thickness_band_mm"],
        "holes": holes,
        "hole_band": hole_band,
        "pin_holes": pin_holes,
        "pin_pilot_band": pin_pilot_band,
        "plate_w": plates["width_nominal"],
        "plate_w_band": plates["width"],
        "reach": plates["reach_nominal"],
        "plate_t": t_sheet,
        "sheet_band": plates["sheet_thickness_band_mm"],
        "lower_y": lower_y,
        "upper_y": upper_y,
        "slot_band": slots["width"],
        "slot_depth": slots["depth_nominal"],
        "slot_depth_band": slots["depth"],
        "arm_band": slots["arm_width"],
        "corner_r_max": slots["corner_r_max"],
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]
    c = g["corners"]
    t = g["t"]

    dspot = CENTRE_DRILL["body_mm"]
    d29 = _shop_tool(plan, shop, "drill-29")["diameter_mm"]
    d16 = _shop_tool(plan, shop, "drill-1-16")["diameter_mm"]
    e8_tool = _shop_tool(plan, shop, "em-eighth")
    e8 = e8_tool["diameter_mm"]
    r8 = e8 / 2
    if not g["hole_band"][0] - 1e-3 <= d29 <= g["hole_band"][1]:
        raise ValueError(f"#29 Ø{d29} outside the screw holes' band {g['hole_band']}")
    if not g["pin_pilot_band"][0] - 1e-3 <= d16 <= g["pin_pilot_band"][1]:
        raise ValueError(
            f"1/16 Ø{d16} outside the pin pilot holes' band {g['pin_pilot_band']}"
        )
    for name, dia in (
        ("strap outline", e8),
        ("slots", e8),
        ("screw drill", d29),
        ("pin drill", d16),
    ):
        if not math.isclose(_cut(plan, name, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{name}' cutter_dia_mm is not its tool's Ø{dia}")
    if not math.isclose(_cut(plan, "screw spot", "cutter_dia_mm"), p["spot_dia_mm"]):
        raise ValueError("'screw spot' cutter_dia_mm is not process.spot_dia_mm")
    if not p["spot_dia_mm"] < d16:
        raise ValueError("the spot is not under the 1/16 pin pilot drill")

    _agree(plan, "blank_thickness_min_mm", g["t_band"][0])
    _agree(plan, "blank_thickness_max_mm", g["t_band"][1])
    _agree(plan, "sheet_thickness_min_mm", g["sheet_band"][0])
    _agree(plan, "sheet_thickness_max_mm", g["sheet_band"][1])
    t_min, t_max = p["blank_thickness_min_mm"], p["blank_thickness_max_mm"]
    _agree(plan, "blank_length_min_mm", p["blank_length_in"] * IN)
    _agree(plan, "blank_length_max_mm", p["blank_length_max_in"] * IN)
    bar_w = p["blank_width_in"] * IN

    # The spoil plate sits on its parallels over the taped-hold bond (Op 40).
    support = (
        p["parallel_height_mm"] + p["spoil_plate_thickness_mm"] + p["spoil_bond_mm"]
    )
    _agree(plan, "support_height_mm", support)
    nominal = p["vise_jaw_height_mm"] - support
    _agree(plan, "jaw_top_mm", nominal)
    if not p["jaw_top_min_mm"] <= nominal <= p["jaw_top_max_mm"]:
        raise ValueError("process.jaw_top_mm is outside the gauged jaw-top band")
    if p["jaw_top_min_mm"] < t_max + 1e-6:
        raise ValueError("the jaws' top is under the thickest bar")
    jaw_top = p["jaw_top_max_mm"]
    if p["spoil_plate_width_mm"] >= bar_w:
        raise ValueError("the spoil plate is not narrower than the bar")
    through = p["outline_through_mm"]
    bottom = -through
    clear = jaw_top + CLEAR_MM

    e1 = p["top_waste_mm"]
    edge = p["bar_edge_offset_mm"]
    x_lo = min(pt[0] for pt in c.values())
    x_hi = max(pt[0] for pt in c.values())
    _agree(plan, "bar_edge_offset_mm", x_hi + (bar_w - (x_hi - x_lo)) / 2)

    def strap_xy(x: float, y: float) -> tuple[float, float]:
        return (e1 - y, x - edge)

    corners = [
        strap_xy(*c[key])
        for key in ("outer_top", "inner_top", "inner_foot", "outer_foot")
    ]
    ys = [y for _x, y in corners]
    strips = {
        "fixed-jaw side": -max(ys) - e8,
        "moving-jaw side": bar_w + min(ys) - e8,
        "left end": e1 - e8,
        "right end": p["blank_length_min_mm"] - e1 - g["rise"] - e8,
    }
    for what, width in strips.items():
        if width < STRIP_MIN_MM - 1e-6:
            raise ValueError(
                f"the strap blank's {what} strip is {width:.2f} mm past the cutter"
            )
    holes_xy = [strap_xy(*pt) for pt in g["holes"]]
    pin_holes_xy = [strap_xy(*pt) for pt in g["pin_holes"]]
    all_holes_xy = [*holes_xy, *pin_holes_xy]
    spoil_at = p["spoil_plate_start_max_mm"]
    if not 0.0 < p["spoil_plate_start_min_mm"] < spoil_at:
        raise ValueError("process.spoil_plate_start band is not inside the blank")
    for hx, _hy in holes_xy:
        if hx - d29 / 2 < spoil_at + CLEARANCE_MM:
            raise ValueError("a screw hole is off the spoil plate's left end")
    for hx, _hy in pin_holes_xy:
        if hx - d16 / 2 < spoil_at + CLEARANCE_MM:
            raise ValueError("a pin pilot hole is off the spoil plate's left end")
    if corners[0][0] - 2 * r8 < spoil_at - 1e-6:
        raise ValueError("the outline's plunge at the top end is off the spoil plate")
    # The plate runs past the longest blank's right end at its leftmost
    # placement, so the whole strap (foot included) is cut over it and the
    # plan's beam seat to the blank's end is true (owner ruling 2026-12-07,
    # option B).
    if (
        p["spoil_plate_start_min_mm"] + p["spoil_plate_length_mm"]
        < p["blank_length_max_mm"] - 1e-6
    ):
        raise ValueError("the spoil plate stops short of the blank's right end")

    spot_z = t_min - _spot_depth(p["spot_dia_mm"])
    _agree(plan, "spot_z_mm", spot_z)
    tip = -(p["drill_past_mm"] + _point(d29))
    _agree(plan, "drill_tip_mm", tip)
    pin_tip = -(p["drill_past_mm"] + _point(d16))
    _agree(plan, "pin_drill_tip_mm", pin_tip)
    if not math.isclose(
        _op_with_cut(plan, "screw drill")[0]["peck"]["step_mm"], d29, abs_tol=1e-3
    ):
        raise ValueError("'screw drill' pecks are not one drill diameter")
    if not math.isclose(
        _op_with_cut(plan, "pin drill")[0]["peck"]["step_mm"], d16, abs_tol=1e-3
    ):
        raise ValueError("'pin drill' pecks are not one drill diameter")

    n = int(p["outline_levels"])
    step = (t_max + through) / n
    _agree(plan, "outline_level_mm", step)
    levels = [_r(t_max - k * step) for k in range(1, n + 1)]
    if not math.isclose(_cut(plan, "strap outline", "axial_doc_mm"), step, abs_tol=1e-3):
        raise ValueError("'strap outline' axial_doc_mm is not process.outline_level_mm")
    if e8_tool["flute_length_mm"] < t_max + through + SAFE_MM:
        raise ValueError("the 1/8 in end mill's flutes do not reach through the bar")
    tab_top = p["tab_thickness_mm"]
    _agree(plan, "tab_top_mm", tab_top)
    if not levels[-1] < 0 < tab_top < levels[0]:
        raise ValueError("the tabs do not stand between the outline's levels")
    tab_w = p["tab_width_mm"]

    def tabs_on(
        name: str, corners_: list, side: int, stations: list[float]
    ) -> list[dict[str, Any]]:
        out = []
        for k, x in enumerate(stations):
            box = _tab_box(corners_, side, x, r8, tab_w)
            box.update(
                name=f"{name} {k + 1}",
                top=tab_top,
                floor=0.0,
                thickness=p["tab_thickness_mm"],
            )
            out.append(box)
        return out

    strap_stations = [
        p[f"tab_station_{k}_mm"] for k in range(1, int(p["strap_tabs"]) + 1)
    ]
    margin = tab_w / 2 + r8 + r8 + 1.0
    for x in strap_stations:
        if not corners[0][0] + margin <= x <= corners[3][0] - margin:
            raise ValueError("a strap tab's box reaches the corners at the strap's ends")
    gaps = [b - a for a, b in zip([corners[0][0]] + strap_stations, strap_stations)]
    gaps.append(corners[3][0] - strap_stations[-1])
    if max(gaps) > p["tab_pitch_max_mm"] + 1e-6:
        raise ValueError("a run of the strap between tabs is over process.tab_pitch_max_mm")
    strap_tabs = tabs_on("strap inner", corners, 1, strap_stations) + tabs_on(
        "strap outer", corners, 3, strap_stations
    )
    strap_outline = _laps(corners, r8, 0, levels, t_max, strap_tabs, clear)

    # pn-pen-hanger-02-slots: bonded hanger in the vise, brass U-guide up.
    half_w = g["plate_w"] / 2
    z_end = -(g["t"] + g["reach"])
    x_outer = half_w
    foot_y = g["corners"]["outer_foot"][1]
    slot_y = 0.0 - x_outer
    lower = (g["lower_y"] - foot_y, g["lower_y"] + g["plate_t"] - foot_y)
    upper = (g["upper_y"] - foot_y, g["upper_y"] + g["plate_t"] - foot_y)
    _agree(plan, "plate_gap_mm", upper[0] - lower[1])
    _agree(plan, "u_inner_span_mm", upper[0] - lower[1])
    offset = p["slot_offset_mm"]
    width = e8 + 2 * offset
    _agree(plan, "slot_width_mm", width)
    if not g["slot_band"][0] + 0.01 <= width <= g["slot_band"][1] - 0.01:
        raise ValueError(f"slot {width:.4f} wide is not inside its band {g['slot_band']}")
    arm = half_w - width / 2
    if not g["arm_band"][0] <= arm <= g["arm_band"][1]:
        raise ValueError(f"the slot's arms {arm:.3f} wide are outside their band")
    if offset >= r8:
        raise ValueError("the slot's two passes leave a ridge between them")
    if g["corner_r_max"] <= 0:
        raise ValueError("the slots' corner limit is not a positive radius")
    m = int(p["slot_levels"])
    depth = g["slot_depth"]
    _agree(plan, "slot_level_mm", depth / m)
    if depth / m > p["slot_level_max_mm"] + 1e-6:
        raise ValueError("a slot level is deeper than process.slot_level_max_mm")
    if not math.isclose(_cut(plan, "slots", "axial_doc_mm"), depth / m, abs_tol=1e-3):
        raise ValueError("'slots' axial_doc_mm is not process.slot_level_mm")
    slot_levels = [_r(-depth * k / m) for k in range(1, m + 1)]
    if e8_tool["flute_length_mm"] < depth + CLEARANCE_MM:
        raise ValueError("the 1/8 in end mill's flutes do not reach the slot's floor")
    strap_back = p["support_block_mm"]
    packing_support = p["packing_support_mm"]
    jaw_top_6 = p["vise_jaw_height_mm"] - strap_back - (g["t"] + g["reach"])
    _agree(plan, "slot_jaw_top_mm", jaw_top_6)
    packing_top = packing_support + p["packing_block_mm"] - (strap_back + g["t"] + g["reach"])
    _agree(plan, "packing_top_mm", packing_top)
    if jaw_top_6 >= 0.0:
        raise ValueError("the jaws' top stands over the flanges' far ends")
    if packing_support < strap_back + t_max + CLEARANCE_MM - 1e-6:
        raise ValueError("the packing blocks' underside does not clear the thickest strap")
    if p["vise_jaw_height_mm"] - packing_support < p["vise_grip_min_mm"] - 1e-6:
        raise ValueError("the jaws grip the U-guide less than the shop's minimum")
    if p["packing_width_mm"] < (x_hi - x_outer) + CLEARANCE_MM - 1e-6:
        raise ValueError("the fixed jaw does not clear the strap's flared +X edge")
    if p["packing_width_mm"] < (x_outer - 2 * half_w - x_lo) + CLEARANCE_MM - 1e-6:
        raise ValueError("the moving jaw does not clear the strap's flared -X edge")
    proj = p["slot_projection_min_mm"]
    if -depth + proj < packing_top + CLEARANCE_MM - 1e-6:
        raise ValueError("the 1/8 in end mill's collet reaches the packing block")
    if proj < e8_tool["flute_length_mm"] + 1.0 - 1e-6:
        raise ValueError("the 1/8 in end mill would be gripped on its flutes")
    x_start = upper[1] + r8 + CLEARANCE_MM
    x_end = lower[0] - r8 - CLEARANCE_MM
    clear_6 = max(packing_top, 0.0) + CLEAR_MM
    ya, yb = slot_y - offset, slot_y + offset
    slots = [
        f"G0 Z{_r(clear_6):.3f}",
        f"G0 {_xy(x_start, ya)}",
        f"G0 Z{_r(SAFE_MM):.3f}",
    ]
    for z in slot_levels:
        slots += [
            f"G1 Z{_r(z):.3f} F{{feed}}",
            f"G1 {_xy(x_end, ya)} F{{feed}}",
            f"G1 {_xy(x_end, yb)} F{{feed}}",
            f"G1 {_xy(x_start, yb)} F{{feed}}",
            f"G1 {_xy(x_start, ya)} F{{feed}}",
        ]
    slots.append(f"G0 Z{_r(clear_6):.3f}")

    for what, deepest, projection in (
        ("1/8 in end mill's collet", bottom, p["eighth_projection_min_mm"]),
        ("#29's chuck", tip, p["drill_projection_min_mm"]),
        ("1/16's chuck", pin_tip, p["drill_projection_min_mm"]),
        ("centre drill's chuck", spot_z, p["drill_projection_min_mm"]),
    ):
        if deepest + projection < jaw_top + CLEARANCE_MM - 1e-6:
            raise ValueError(f"the {what} nose reaches the jaw tops")
    if p["eighth_projection_min_mm"] < e8_tool["flute_length_mm"] + 1.0 - 1e-6:
        raise ValueError("the 1/8 in end mill would be gripped on its flutes")

    e8_setting = shop["settings"][_op_with_cut(plan, "strap outline")[0]["settings"]]
    sl_setting = shop["settings"][_op_with_cut(plan, "slots")[0]["settings"]]
    for setting in (e8_setting, sl_setting):
        if setting["tool"] != "endmill-carbide-3fl-1-8":
            raise ValueError(f"setting for {setting['tool']} named for 1/8 end mill")
    _agree(plan, "em_rpm", e8_setting["rpm"])
    _agree(
        plan,
        "em_feed_per_min_mm",
        e8_setting["rpm"] * e8_setting["flutes"] * e8_setting["chip_load_mm_per_tooth"],
    )
    _agree(plan, "slot_rpm", sl_setting["rpm"])
    _agree(
        plan,
        "slot_feed_per_min_mm",
        sl_setting["rpm"] * sl_setting["flutes"] * sl_setting["chip_load_mm_per_tooth"],
    )
    speeds = {}
    for name, rpm_key, feed_key in (
        ("screw spot", "spot_rpm", "spot_feed_per_min_mm"),
        ("screw drill", "drill_rpm", "drill_feed_per_min_mm"),
        ("pin drill", "pin_drill_rpm", "pin_drill_feed_per_min_mm"),
        ("strap outline", "em_rpm", "em_feed_per_min_mm"),
        ("slots", "slot_rpm", "slot_feed_per_min_mm"),
    ):
        op, cut = _op_with_cut(plan, name)
        rpm = _resolve(plan, cut.get("rpm", op.get("rpm", p[rpm_key])), f"'{name}' rpm")
        if not math.isclose(rpm, p[rpm_key]):
            raise ValueError(f"'{name}' rpm {rpm:g} is not process.{rpm_key}")
        if "feed_mm_min" in cut:
            feed = _cut(plan, name, "feed_mm_min")
            if not math.isclose(feed, p[feed_key], abs_tol=1e-6):
                raise ValueError(f"'{name}' feed_mm_min is not process.{feed_key}")
        speeds[name] = (p[rpm_key], p[feed_key])
    plunge = p["plunge_feed_per_min_mm"]

    names = {t_["id"]: t_["name"] for t_ in plan["tools"]}
    numbers = {
        t_["id"]: k
        for k, t_ in enumerate((t_ for t_ in plan["tools"] if t_["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    frames = {
        "strap": {"origin": [edge, e1, -t], "axes": [[0, -1, 0], [1, 0, 0], [0, 0, 1]]},
        "slots": {
            "origin": [x_outer, foot_y, z_end],
            "axes": [[0, 1, 0], [1, 0, 0], [0, 0, -1]],
        },
    }
    stock_strap = ((0.0, p["blank_length_max_mm"]), (-bar_w, 0.0), (0.0, t_max))
    stock_slots = (
        (0.0, g["rise"]),
        (x_lo - x_outer, x_hi - x_outer),
        (-(g["t"] + g["reach"]), 0.0),
    )

    def job(
        key: str,
        label: str,
        tool: str,
        dia: float,
        shape: str,
        rpm: float,
        feed: float,
        plunge_: float,
        frame: str,
        stock: tuple,
        lines: list[str],
        flutes: int | None = None,
        tip_angle: float | None = None,
    ) -> dict[str, Any]:
        return {
            "tool": tool,
            "dia": dia,
            "shape": shape,
            "flutes": flutes,
            "tip_angle": tip_angle,
            "rpm": rpm,
            "feed": feed,
            "plunge": plunge_,
            "frame": frame,
            "label": label,
            "stock": stock,
            "ops": [[key, label, lines]],
        }

    sp_rpm, sp_feed = speeds["screw spot"]
    dr_rpm, dr_feed = speeds["screw drill"]
    pdr_rpm, pdr_feed = speeds["pin drill"]
    em_rpm, em_feed = speeds["strap outline"]
    sl_rpm, sl_feed = speeds["slots"]
    jobs = [
        job(
            "strap_spot",
            "spot 2x screw and 2x pin pilot holes",
            "spot",
            dspot,
            "drill",
            sp_rpm,
            sp_feed,
            sp_feed,
            "strap",
            stock_strap,
            _spot_all(all_holes_xy, t_max, spot_z, clear),
            tip_angle=CENTRE_DRILL["point_deg"],
        ),
        job(
            "strap_drill",
            "drill 2x screw holes #29",
            "drill-29",
            d29,
            "drill",
            dr_rpm,
            dr_feed,
            dr_feed,
            "strap",
            stock_strap,
            _pecked_all(holes_xy, t_max, tip, d29, clear),
            tip_angle=DRILL_POINT_DEG,
        ),
        job(
            "strap_pin_drill",
            "drill 2x alignment pin pilot holes 1/16",
            "drill-1-16",
            d16,
            "drill",
            pdr_rpm,
            pdr_feed,
            pdr_feed,
            "strap",
            stock_strap,
            _pecked_all(pin_holes_xy, t_max, pin_tip, d16, clear),
            tip_angle=DRILL_POINT_DEG,
        ),
        job(
            "strap_outline",
            "strap outline on tabs",
            "em-eighth",
            e8,
            "endmill",
            em_rpm,
            em_feed,
            plunge,
            "strap",
            stock_strap,
            strap_outline,
            flutes=3,
        ),
        job(
            "slots",
            "both slots in line",
            "em-eighth",
            e8,
            "endmill",
            sl_rpm,
            sl_feed,
            sl_feed,
            "slots",
            stock_slots,
            slots,
            flutes=3,
        ),
    ]

    long = p["blank_length_max_mm"] + 2 * JAW_DEPTH_MM
    jaws = [
        _box("fixed jaw", (-JAW_DEPTH_MM, long), (0.0, JAW_DEPTH_MM), jaw_top),
        _box(
            "moving jaw",
            (-JAW_DEPTH_MM, long),
            (-bar_w - JAW_DEPTH_MM, -bar_w),
            jaw_top,
        ),
    ]
    gap = 2 * half_w + p["packing_width_mm"]
    span6 = (p["slot_jaw_start_mm"], p["slot_jaw_start_mm"] + p["vise_jaw_width_mm"])
    w_max = g["slot_band"][1]
    keep6 = [
        _box(
            "fixed jaw",
            span6,
            (p["packing_width_mm"], p["packing_width_mm"] + JAW_DEPTH_MM),
            jaw_top_6,
        ),
        _box(
            "fixed packing block",
            (0.0, p["packing_length_mm"]),
            (0.0, p["packing_width_mm"]),
            packing_top,
        ),
        _box("moving jaw", span6, (-gap - JAW_DEPTH_MM, -gap), jaw_top_6),
        _box(
            "moving packing block",
            (0.0, p["packing_length_mm"]),
            (-gap, -2 * half_w),
            packing_top,
        ),
    ]
    for name, (a, b) in (("lower flange", lower), ("upper flange", upper)):
        keep6 += [
            _box(f"{name} outer arm", (a, b), (slot_y + w_max / 2, 0.0), 0.0),
            _box(f"{name} inner arm", (a, b), (-2 * half_w, slot_y - w_max / 2), 0.0),
        ]
    corners6 = [
        [_r(x), _r(slot_y + s * g["slot_band"][0] / 2)]
        for a, b in (lower, upper)
        for x in (a, (a + b) / 2, b)
        for s in (-1.0, 1.0)
    ]

    tn = numbers
    expect: list[list[Any]] = []
    elements = _elements(corners, "strap")
    hole_centres = [[_r(hx), _r(hy)] for hx, hy in holes_xy]
    pin_hole_centres = [[_r(hx), _r(hy)] for hx, hy in pin_holes_xy]
    all_hole_centres = [*hole_centres, *pin_hole_centres]
    name = "pn-pen-hanger-01-strap"
    expect += [
        [
            name,
            "tool_changes",
            {
                "z_top": jaw_top,
                "tools": [tn["spot"], tn["drill-29"], tn["drill-1-16"], tn["em-eighth"]],
                "loads_first": True,
            },
        ],
        [name, "spindle", {"rpm": [[sp_rpm], [dr_rpm], [pdr_rpm], [em_rpm]]}],
        [name, "pauses", {"z_top": jaw_top, "count": 0}],
        [name, "depth", {"z_min": _r(min(tip, pin_tip, bottom))}],
        [f"{name}@0", "holes", {"centres": all_hole_centres, "z_bottom": _r(spot_z)}],
        [f"{name}@0", "rapids_clear", {"z_top": t_max}],
        [f"{name}@0", "vertical_below_top", {"z_top": t_max}],
        [f"{name}@0", "air_feed", {"z_top": t_max}],
        [f"{name}@0", "keep_out", {"radius": dspot / 2, "boxes": jaws}],
        [f"{name}@1", "holes", {"centres": hole_centres, "z_bottom": _r(tip)}],
        [f"{name}@1", "rapids_clear", {"z_top": t_max, "open_holes": hole_centres}],
        [f"{name}@1", "vertical_below_top", {"z_top": t_max}],
        [f"{name}@1", "air_feed", {"z_top": t_max}],
        [f"{name}@1", "keep_out", {"radius": d29 / 2, "boxes": jaws}],
        [f"{name}@2", "holes", {"centres": pin_hole_centres, "z_bottom": _r(pin_tip)}],
        [f"{name}@2", "rapids_clear", {"z_top": t_max, "open_holes": pin_hole_centres}],
        [f"{name}@2", "vertical_below_top", {"z_top": t_max}],
        [f"{name}@2", "air_feed", {"z_top": t_max}],
        [f"{name}@2", "keep_out", {"radius": d16 / 2, "boxes": jaws}],
        [f"{name}@3", "rapids_clear", {"z_top": t_max}],
        [f"{name}@3", "air_feed", {"z_top": t_max}],
        [f"{name}@3", "depth", {"z_min": _r(bottom)}],
        [f"{name}@3", "keep_out", {"radius": r8, "boxes": jaws}],
        [
            f"{name}@3",
            "outline",
            {
                "elements": elements,
                "z_top": t_max,
                "passes": [{"offset": r8, "levels": levels}],
                "tabs": strap_tabs,
                "cut": "conventional",
                "part": "left",
            },
        ],
    ]
    name = "pn-pen-hanger-02-slots"
    expect += [
        [
            name,
            "tool_changes",
            {
                "z_top": max(packing_top, 0.0),
                "tools": [tn["em-eighth"]],
                "loads_first": True,
            },
        ],
        [name, "spindle", {"rpm": [[sl_rpm]]}],
        [name, "pauses", {"z_top": 0.0, "count": 0}],
        [name, "depth", {"z_min": _r(-depth)}],
        [name, "rapids_clear", {"z_top": 0.0}],
        [name, "air_feed", {"z_top": 0.0}],
        [name, "keep_out", {"radius": r8, "boxes": keep6}],
        [name, "cleared", {"points": corners6, "radius": r8, "z": _r(-depth)}],
    ]

    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides={
            # Setup 3 stands the U-guide on packing blocks; the plan specifies slot_projection_min_mm.
            "pn-pen-hanger-02-slots": {"projections": {0: p["slot_projection_min_mm"]}},
        },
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
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc, f"Pen hanger {key}", ctx["step"], frame["origin"], frame["axes"]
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


AS_MACHINED_NOT_COVERED = (
    "a built-up part: the STEP is the steel strap with a one-piece bent C260 brass"
    " U-guide bracket bonded to its front before pn-pen-hanger-02-slots cuts both"
    " slots in line, and its 2x 1/16 pin pilot holes are opened to #52 at assembly"
    " after match-drilling MHA-MG-08"
)

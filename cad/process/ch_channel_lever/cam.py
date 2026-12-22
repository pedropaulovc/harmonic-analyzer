"""FreeCAD CAM recipe for MHA-CH-02, the channel lever.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The lever's sizes come
from the feature export (hub, plate faces, outline, bore and holes); the
blank, the load, the steps, the tabs and the holding from ``plan.toml``
``[parameters]`` and ``milling_cuts``; cutter diameters, speeds and feeds
from the shop (``shop/``) and the plan's authored drill settings. Every path
is written here (``rt.custom``): lines and arcs a recipe can state exactly.
Typed here, because neither record carries them: the #1 centre drill's
catalogue geometry (it sets the spot depth), the twist drill's 118° point,
the approach, safe and clearance heights and the vise jaws' depth
(keep-out shapes only).

Route (plan text in ``plan.toml``): four 5/16 x 1 in blanks per load, side by
side across the jaws on a faced 5/8 in aluminium spoil plate on 1 in
parallels. Side B up: ch-channel-lever-01-face-b faces B to the hub's thickness, ch-channel-lever-02-pocket-b pockets B
down to the plate's near face (the 1/2 in end mill's slot and its arc round
the hub, then the 1/8 in end mill's rings into the bar-to-hub roots), ch-channel-lever-03-bore
spots the fulcrum bore and the #47 and #21 holes in one centre-drill pass
(each at its own surface), drills the bores D, then opens them F (owner
ruling 2026-11-24, fit audit question 1: no reamer), ch-channel-lever-04-holes drills the #47 and
#21 holes (#4598: one centre-drill load per load of four, not two; the bore
check between the files uses no T3). Turned over, side A up: ch-channel-lever-05-pocket-a pockets A to the plate's far face,
and with the 1/8 in end mill clears round the hubs and the waste beside the bars to that face,
ch-channel-lever-06-outline cuts the outline on six bar tabs with the same tool, which leaves
the two bar-to-hub roots at its own radius, R.0625, inside the drawing's
2X R.065 (.060-.070; owner ruling 2026-11-23, tool audit Q9: no 5/64 in
cutter), and ch-channel-lever-07-hub, on the same tool, rounds the hubs below the plate
to the seventh tab. ch-channel-lever-08-tabs, still on the same tool and with the whole load otherwise
finished, mills two of each lever's seven tabs off along the outline's own path (owner ruling
2026-12-21, #4729); five stay for the saw. A switch to a plate fixture replaces
ch-channel-lever-06-outline, ch-channel-lever-07-hub, ch-channel-lever-08-tabs and their setups only.

Work stop (owner ruling 2026-11-24, on the sh_column_clamp sheet: "Yes,
use the work stop for X0"): the owned work stop's rod lies between the jaws
with its tip on the spoil plate's left end at X0, wholly under the plate's
top, so the plate, never gripped, keeps its place in X and every load's
ends, flushed to it, come back to the first load's X0. The rod is a
keep-out of every program, with the plan's clearance above its highest top.

Work frames (G54), each set in its setup: X0 the blanks' left ends (flush),
Y0 the fixed jaw, Z0 the spoil plate's top. Blank k's centre line is Y
−(k + ½) × the pitch; the hub centre is ``hub_from_end_mm`` from the left
end. Side B up (ch-channel-lever-01-face-b to ch-channel-lever-04-holes): the lever turned about X (model y → −Y, model
z → −Z, face A on the plate). Side A up (ch-channel-lever-05-pocket-a to ch-channel-lever-08-tabs): model axes, face B on
the plate.

Toolpath rules (owner rulings 2026-11-16): plunges beside the stock at the
cutting feed, plunges into metal at the plan's slow feed, real G0 above the
stock.
"""

from __future__ import annotations

import math
from typing import Any

from _cam_flatbar import (
    CENTRE_DRILL,
    CLEAR_MM,
    DRILL_POINT_DEG,
    PLAN_TOL_MM,
    SAFE_MM,
    agree as _agree,
    arc as _arc,
    cut as _cut,
    levels as _levels,
    op_with_cut as _op_with_cut,
    pecked as _pecked,
    point as _point,
    r as _r,
    setting as _setting,
    shop_tool as _shop_tool,
    spot as _spot,
    spot_depth as _spot_depth,
    xy as _xy,
)

STEM = "ch_channel_lever"
COMMENT = "MHA-CH-02 channel lever, four per load"
# Programs in order, each listing its operation keys. A program whose keys
# are grouped in tuples is one section per group (a FreeCAD Job), joined at
# M6 tool changes.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("ch-channel-lever-01-face-b", ("face_b",)),
    ("ch-channel-lever-02-pocket-b", (("pocket_b",), ("rings_b",))),
    ("ch-channel-lever-03-bore", (("spots",), ("bore_drill",), ("bore_open",))),
    ("ch-channel-lever-04-holes", (("drill_47",), ("drill_21",))),
    ("ch-channel-lever-05-pocket-a", (("pocket_a",), ("rings_a",))),
    ("ch-channel-lever-06-outline", ("outline",)),
    # Its own program, not a second ch-channel-lever-06-outline section: on the same tool at the
    # same speed the post joins sections with no M6 or M0, so ch-channel-lever-06-outline's
    # per-section checks could not tell the outline's passes from these.
    ("ch-channel-lever-07-hub", ("outline_hub",)),
    # Its own file: the kerfs are cleared of chips before the cutter goes
    # back into them.
    ("ch-channel-lever-08-tabs", ("tabs_off",)),
)
# Every program loads its own first tool (M6, the tool setter), but
# ch-channel-lever-07-hub and ch-channel-lever-08-tabs: they run on the 1/8 in end mill
# ch-channel-lever-06-outline left in the spindle, already touched off.
LOAD_FIRST_TOOL = tuple(
    name for name, _ops in PROGRAMS if name not in ("ch-channel-lever-07-hub", "ch-channel-lever-08-tabs")
)
# Rule T-grip (cam_nc's grip report) is enforced on every vise setup but
# the one the plan's Rule T-grip note argues, waived by its setup id.
ENFORCE_GRIP = True
GRIP_WAIVERS = {
    "side-b-face-pocket": "the 5/16 in flat cannot stand .125 over the jaw tops and keep the 6 mm grip on any support "
    "(plan.toml Rule T-grip note)",
}
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these.
CAM_TOOLS = (
    "em-half",
    "em-eighth",
    "spot",
    "drill-47",
    "drill-21",
    "drill-d",
    "drill-f",
)
IN = 25.4
# Passes start and finish with the cutter this far clear of the stock.
APPROACH_MM = 2.54
# Keep-outs: each vise jaw's depth outward from the gripped face.
JAW_DEPTH_MM = IN
# How far the cutter centre may stray from its offset round the outline.
OUTLINE_TOL_MM = 0.05
# The shop's rigidity screen (cad/docs/traveler-guidelines.md rule T9, owner
# ruling 2026-11-28): no cut station more than about 1 in past the work's
# jaws, parallels, blocks or clamp points with nothing under or on it.
RIGID_REACH_MAX_MM = IN
# The shop's parallels, the two 6 in sets' heights, 1/2 to 1-5/8 in by 1/8
# (shop-equipment fixtures.parallels-lms-1232; owner ruling 2026-12-10: no
# other set): every parallel the plan stands on is one of them.
LMS_1232_HEIGHTS_MM = tuple(n * IN / 8 for n in range(4, 14))
# How far the work stop's rod is taken to run out from the plate's end it
# touches (a keep-out shape only; the owned stop's rod is 10 in).
STOP_REACH_MM = 4 * IN


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _mid(band: list[float]) -> float:
    return (band[0] + band[1]) / 2


def _polar(c: tuple[float, float], radius: float, deg: float) -> tuple[float, float]:
    a = math.radians(deg)
    return (c[0] + radius * math.cos(a), c[1] + radius * math.sin(a))


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The lever's sizes from the export, each checked against the frame the
    recipe assumes: its length along model X from the fulcrum bore at the
    origin, its width along Y, its faces along Z (B, the near face, at −Z)."""
    f = features["features"]
    planes = {}
    for name in ("hub_near_face", "hub_far_face", "plate_near_face", "plate_far_face"):
        plane = f[name]["plane"]
        if plane["axis"] != "z":
            raise ValueError(f"{name} is not a Z plane")
        planes[name] = plane["value"]
    if not (
        planes["hub_near_face"]
        < planes["plate_near_face"]
        < planes["plate_far_face"]
        < planes["hub_far_face"]
    ):
        raise ValueError(
            f"the faces are not hub B, plate B, plate A, hub A up Z: {planes}"
        )
    holes = {}
    for name in ("fulcrum_bore", "bar_pin_hole", "spring_hole"):
        hole = f[name]
        if hole["axis"] != [0.0, 0.0, 1.0] or not hole.get("thru"):
            raise ValueError(f"{name} is not a through hole along Z")
        if hole["at"][1] != 0.0:
            raise ValueError(f"{name} is off the lever's centre line")
        holes[name] = {"x": hole["at"][0], "dia": hole["dia"]}
    if holes["fulcrum_bore"]["x"] != 0.0 or f["hub"]["at"][:2] != [0.0, 0.0]:
        raise ValueError("the hub and fulcrum bore are not at the model origin")
    outline = f["outline"]
    tangent = outline["taper_tangent_at"]
    tip = outline["tip_at"]
    if tip[1] != 0.0 or tangent[1] <= 0:
        raise ValueError(
            "the tip is not on the centre line, its tangent point above it"
        )
    return {
        "hub_band": f["hub_far_face"]["length"],
        "offset_band": f["plate_near_face"]["offset"],
        "plate_band": f["plate_far_face"]["thickness"],
        "hub_r": f["hub"]["dia_nominal"] / 2,
        "bar_half": outline["bar_height_nominal"] / 2,
        "taper_start": outline["taper_start_nominal"],
        "tangent": (tangent[0], tangent[1]),
        "tip": (tip[0], 0.0),
        "tip_r": outline["tip_radius_nominal"],
        "root_corner_r": outline["root_corner_r"],
        "holes": holes,
    }


def _outline(
    g: dict[str, Any], h: tuple[float, float], r: float, name: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The lever's outline about hub centre ``h`` in a side-A-up frame,
    anticlockwise (conventional outside with a clockwise spindle), and the
    corners of the cutter-centre path at offset ``r``. Each bar edge meets
    the hub in an inside corner the cutter leaves at its own radius, so the
    elements end at that fillet's tangent points."""
    hx, hy = h
    hub_r, half, ts = g["hub_r"], g["bar_half"], g["taper_start"]
    tx, ty = g["tangent"]
    c = (hx + g["tip"][0], hy)
    big = hub_r + r
    jx = math.sqrt(big * big - (half + r) ** 2)
    corner_deg = math.degrees(math.atan2(half + r, jx))

    def mirror(point: tuple[float, float]) -> tuple[float, float]:
        return (point[0], 2 * hy - point[1])

    top_p, top_t = (hx + ts, hy + half), (hx + tx, hy + ty)
    hub_end = _polar(h, hub_r, corner_deg)
    w = (hx - hub_r, hy)
    elements = [
        {
            "name": f"{name} bottom",
            "start": mirror((hx + jx, hy + half)),
            "end": mirror(top_p),
        },
        {"name": f"{name} bottom taper", "start": mirror(top_p), "end": mirror(top_t)},
        {"name": f"{name} tip", "start": mirror(top_t), "end": top_t, "centre": c},
        {"name": f"{name} top taper", "start": top_t, "end": top_p},
        {"name": f"{name} top", "start": top_p, "end": (hx + jx, hy + half)},
        {"name": f"{name} hub top", "start": hub_end, "end": w, "centre": h},
        {"name": f"{name} hub bottom", "start": w, "end": mirror(hub_end), "centre": h},
    ]
    for e in elements:
        e["tol"] = OUTLINE_TOL_MM
    # The top taper runs from T to P; outward is its right side.
    dx, dy = top_p[0] - top_t[0], top_p[1] - top_t[1]
    length = math.hypot(dx, dy)
    normal = (dy / length, -dx / length)
    tip_deg = math.degrees(math.atan2(ty, tx - g["tip"][0]))
    path = {
        "p": top_p,
        "p_line": (top_p[0], top_p[1] + r),
        "p_taper": (top_p[0] + normal[0] * r, top_p[1] + normal[1] * r),
        "t": _polar(c, g["tip_r"] + r, tip_deg),
        "j": (hx + jx, hy + half + r),
        "w": (hx - big, hy),
        "c": c,
        "corner_deg": corner_deg,
        "big": big,
    }
    return elements, path


def _beside(elements: list[dict[str, Any]], distance: float, step: float = 1.0) -> list[list[float]]:
    """Points ``distance`` outside anticlockwise ``elements`` (the part on
    their left), no more than ``step`` apart, an element's own end included."""
    points = []
    for e in elements:
        (x0, y0), (x1, y1) = e["start"], e["end"]
        if "centre" in e:
            cx, cy = e["centre"]
            radius = math.hypot(x0 - cx, y0 - cy)
            begin = math.atan2(y0 - cy, x0 - cx)
            sweep = (math.atan2(y1 - cy, x1 - cx) - begin) % (2 * math.pi)
            n = max(1, math.ceil(radius * sweep / step))
            for k in range(n + 1):
                a = begin + sweep * k / n
                points.append((cx + (radius + distance) * math.cos(a), cy + (radius + distance) * math.sin(a)))
            continue
        length = math.hypot(x1 - x0, y1 - y0)
        nx, ny = (y1 - y0) / length, (x0 - x1) / length
        n = max(1, math.ceil(length / step))
        points += [
            (x0 + (x1 - x0) * k / n + distance * nx, y0 + (y1 - y0) * k / n + distance * ny)
            for k in range(n + 1)
        ]
    return [[_r(x), _r(y)] for x, y in points]


def _hub_lap(
    h: tuple[float, float],
    path: dict[str, Any],
    z: float,
    box: dict[str, Any] | None = None,
) -> list[str]:
    """The offset path anticlockwise round the hub at ``z``, from the top
    root round the far side to the bottom one, hopping the hub tab's ``box``
    when the lap runs below its ``top``."""
    j = path["j"]
    mirror_j = (j[0], 2 * h[1] - j[1])
    if box is None or z >= box["top"] - 1e-6:
        return [_arc("G3", j, path["w"], h), _arc("G3", path["w"], mirror_j, h)]
    a0, a1 = (
        _polar(h, path["big"], 180.0 - box["deg"]),
        _polar(h, path["big"], 180.0 + box["deg"]),
    )
    return [
        _arc("G3", j, a0, h),
        f"G1 Z{_r(box['top']):.3f} F{{feed}}",
        _arc("G3", a0, a1, h),
        f"G1 Z{_r(z):.3f} F{{plunge}}",
        _arc("G3", a1, mirror_j, h) + " F{feed}",
    ]


def _straight(
    a: tuple[float, float],
    b: tuple[float, float],
    z: float,
    boxes: list[dict[str, Any]],
) -> list[str]:
    """A line of the offset path from ``a`` to ``b`` at ``z``, over each of
    ``boxes`` (a bar tab's box) it crosses below its ``top``: up to the top at
    its first edge, level across it, down at its far edge."""
    lines = []
    lo, hi = sorted((a[0], b[0]))
    crossing = [
        box
        for box in boxes
        if z < box["top"] - 1e-6
        and lo <= box["x"][0]
        and box["x"][1] <= hi
        and box["y"][0]
        <= a[1] + (box["x"][0] - a[0]) * (b[1] - a[1]) / (b[0] - a[0])
        <= box["y"][1]
    ]
    forward = b[0] > a[0]
    crossing.sort(key=lambda box: box["x"][0] if forward else -box["x"][1])
    for box in crossing:
        x0, x1 = (
            (box["x"][0], box["x"][1]) if forward else (box["x"][1], box["x"][0])
        )
        y0 = a[1] + (x0 - a[0]) * (b[1] - a[1]) / (b[0] - a[0])
        y1 = a[1] + (x1 - a[0]) * (b[1] - a[1]) / (b[0] - a[0])
        lines += [
            f"G1 {_xy(x0, y0)} F{{feed}}",
            f"G1 Z{_r(box['top']):.3f} F{{feed}}",
            f"G1 {_xy(x1, y1)} F{{feed}}",
            f"G1 Z{_r(z):.3f} F{{plunge}}",
        ]
    return lines + [f"G1 {_xy(*b)} F{{feed}}"]


def _bar_lap(
    h: tuple[float, float],
    path: dict[str, Any],
    start: tuple[float, float],
    z: float,
    boxes: list[dict[str, Any]],
) -> list[str]:
    """The offset path anticlockwise round the bar at ``z``, from ``start`` on
    the bottom run round the tip to the top root, hopping the bar tabs'
    ``boxes``."""
    hy = h[1]

    def mirror(point: tuple[float, float]) -> tuple[float, float]:
        return (point[0], 2 * hy - point[1])

    p, c = path["p"], path["c"]
    lines = _straight(start, mirror(path["p_line"]), z, boxes)
    lines.append(_arc("G3", mirror(path["p_line"]), mirror(path["p_taper"]), mirror(p)))
    lines += _straight(mirror(path["p_taper"]), mirror(path["t"]), z, boxes)
    lines.append(_arc("G3", mirror(path["t"]), path["t"], c))
    lines += _straight(path["t"], path["p_taper"], z, boxes)
    lines.append(_arc("G3", path["p_taper"], path["p_line"], p))
    lines += _straight(path["p_line"], path["j"], z, boxes)
    return lines


def _lap(
    h: tuple[float, float],
    path: dict[str, Any],
    start: tuple[float, float],
    z: float,
    boxes: list[dict[str, Any]],
) -> list[str]:
    """One anticlockwise lap of the whole offset path at ``z``, from ``start``
    on the bottom run round to it again, hopping the bar tabs' ``boxes``."""
    return (
        _bar_lap(h, path, start, z, boxes)
        + _hub_lap(h, path, z)
        + _straight((path["j"][0], 2 * h[1] - path["j"][1]), start, z, boxes)
    )


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]
    n_blanks = int(p["blanks_per_load"])
    pitch = p["blank_pitch_mm"]
    load = n_blanks * pitch

    # The blank and the load.
    _agree(plan, "blank_length_min_mm", p["blank_length_in"] * IN)
    _agree(plan, "blank_length_max_mm", p["blank_length_max_in"] * IN)
    _agree(plan, "blank_pitch_mm", p["blank_width_in"] * IN)
    t_max = p["blank_thickness_in"] * IN
    _agree(plan, "blank_thickness_max_mm", t_max)
    hub_x = p["hub_from_end_mm"]
    lever_end = g["tip"][0] + g["tip_r"]
    margin = p["end_margin_min_mm"]
    if (
        hub_x - g["hub_r"] < margin
        or p["blank_length_min_mm"] - hub_x - lever_end < margin
    ):
        raise ValueError(
            "the lever does not sit in the shortest blank with its end margins"
        )
    hubs = [(hub_x, -(k + 0.5) * pitch) for k in range(n_blanks)]

    # Faces: the hub's thickness, the plate's offset and thickness at their
    # bands' middles; B is faced to the hub, A stays as bought.
    hub_t = _mid(g["hub_band"])
    offset, plate_t = _mid(g["offset_band"]), _mid(g["plate_band"])
    _agree(plan, "hub_thickness_mm", hub_t)
    _agree(plan, "plate_offset_mm", offset)
    _agree(plan, "plate_thickness_mm", plate_t)
    _agree(plan, "face_removal_max_mm", t_max - hub_t)
    if p["blank_thickness_min_mm"] <= hub_t:
        raise ValueError("the thinnest blank does not clean up at the hub's thickness")
    floor_b = hub_t - offset
    floor_a = offset + plate_t
    _agree(plan, "pocket_b_floor_mm", floor_b)
    _agree(plan, "pocket_a_floor_mm", floor_a)

    # Holding: the spoil plate on the 1 in parallels; the jaws' top above
    # Z0. The traveler gauges the jaws' top above the faced plate, clamped
    # alone, against a band (jaw_top_min_mm-jaw_top_max_mm); the guards and
    # the keep-outs run at that band's ends, so any plate the band accepts is
    # proved. The plate's faced thickness band must land inside it (#3607,
    # D44).
    import cam_nc

    for key in ("parallel_height_mm", "facing_riser_height_mm", "edge_parallel_mm"):
        if not any(
            math.isclose(p[key], h, abs_tol=PLAN_TOL_MM) for h in LMS_1232_HEIGHTS_MM
        ):
            raise ValueError(f"process.{key} is no pair of the 6 in parallels")
    floor = cam_nc.jaw_clearance_min_mm()
    under = p["parallel_height_mm"]
    support = under + p["spoil_plate_thickness_mm"]
    _agree(plan, "support_height_mm", support)
    _agree(
        plan,
        "spoil_plate_thickness_mm",
        (p["spoil_plate_thickness_min_mm"] + p["spoil_plate_thickness_max_mm"]) / 2,
    )
    jaw_top_min, jaw_top_max = p["jaw_top_min_mm"], p["jaw_top_max_mm"]
    grip_min = shop["limits"]["vise_grip_min_mm"]
    if jaw_top_min < grip_min:
        raise ValueError("the jaws grip the blanks less than the shop's minimum")
    # ch-channel-lever-01-face-b faces B over the moving jaw: the band's high end leaves the shop's
    # jaw-clearance floor (cad/config/shop-equipment cnc.toml) under the
    # faced hub (#3607).
    if hub_t - jaw_top_max < floor - 1e-6:
        raise ValueError("the faced blanks do not stand clear of the jaws' top")
    for plate_t_now in (
        p["spoil_plate_thickness_min_mm"],
        p["spoil_plate_thickness_max_mm"],
    ):
        jaw_top_now = p["vise_jaw_height_mm"] - under - plate_t_now
        if not jaw_top_min <= jaw_top_now <= jaw_top_max:
            raise ValueError(
                f"a {plate_t_now:.3f} mm spoil plate puts the jaws' top "
                f"{jaw_top_now:.3f} mm above it, outside the traveler's band"
            )
    # The thinnest plate the band accepts.
    plate_t_min = p["vise_jaw_height_mm"] - under - jaw_top_max
    # The work stop's rod (the plan's stop_* parameters) on the plate's LEFT
    # end at X0, wholly under its top: its top at least stop_rod_drop_min_mm
    # under the plate's top, its underside still on the thinnest plate's end.
    rod_drop_min, rod_drop_max = p["stop_rod_drop_min_mm"], p["stop_rod_drop_max_mm"]
    if not (
        0.0
        < rod_drop_min
        < rod_drop_max
        <= p["spoil_plate_thickness_min_mm"] - p["stop_rod_dia_mm"]
    ):
        raise ValueError(
            f"the stop rod's top band {rod_drop_min:.3f}-{rod_drop_max:.3f} under "
            f"the plate's top does not keep the rod on the plate's end"
        )
    # The plate is faced alone on the 1-1/2 in parallels: the jaws grip it at
    # least the shop's minimum and its faced top stands the jaw-clearance
    # floor over them, so the cutter runs off every edge and leaves no lip at
    # the jaws. It is bought thicker than the band.
    riser = p["facing_riser_height_mm"]
    if p["vise_jaw_height_mm"] - riser < grip_min:
        raise ValueError(
            "the jaws grip the spoil plate on its parallels less than the shop's minimum"
        )
    if (
        riser + p["spoil_plate_thickness_min_mm"] - p["vise_jaw_height_mm"]
        < floor - 1e-6
    ):
        raise ValueError(
            "the spoil plate's faced top does not stand clear over the jaws on its parallels"
        )
    if p["spoil_plate_bought_mm"] <= p["spoil_plate_thickness_max_mm"]:
        raise ValueError("the bought spoil plate leaves nothing to face")
    # Its width, one edge milled: under the narrowest load, so the jaws grip
    # the blanks, not the plate; over the widest load less a parallel, so its
    # far edge stays on the moving parallel even pushed against its jaw.
    _agree(
        plan,
        "spoil_plate_width_mm",
        (p["spoil_plate_width_min_mm"] + p["spoil_plate_width_max_mm"]) / 2,
    )
    load_min = n_blanks * p["blank_width_min_mm"]
    load_max = n_blanks * p["blank_width_max_mm"]
    if p["spoil_plate_width_max_mm"] >= load_min:
        raise ValueError("the jaws would grip the spoil plate, not the narrowest load")
    if p["spoil_plate_width_min_mm"] <= load_max - p["parallel_thickness_mm"]:
        raise ValueError(
            "the spoil plate misses the moving parallel on the widest load"
        )
    # The width op (rigidity, owner ruling 2026-11-29): the plate on its edge
    # on the vise bed between two 1-2-3 blocks a side, on end on a parallel
    # pair each, the jaws closed on the blocks. They and the bought plate fit
    # the vise's opening; the jaws grip the blocks the shop's minimum and
    # fraction over their pair; the blocks clamp the shop's fraction of the
    # plate's width; the end mill's tip, at the milled edge, passes the
    # jaw-clearance floor over the blocks; and the bought edge and the
    # plate's ends stand no more than the rigidity screen past them.
    fraction = shop["limits"]["vise_grip_fraction_min"]
    block_h = p["edge_block_height_mm"]
    under_blocks = p["edge_parallel_mm"]
    opening = shop["workholding"]["vise-pm-6"]["opening_mm"]
    if 2 * p["edge_block_across_mm"] + p["spoil_plate_bought_mm"] > opening:
        raise ValueError(
            "the edge blocks and the spoil plate do not fit the vise's opening"
        )
    if p["vise_jaw_height_mm"] - under_blocks < max(grip_min, fraction * block_h):
        raise ValueError(
            "the jaws grip the edge blocks less than the shop's minimum or fraction"
        )
    if block_h < fraction * p["spoil_plate_bought_width_mm"]:
        raise ValueError(
            "the edge blocks clamp less than the shop's fraction of the spoil plate"
        )
    if p["spoil_plate_width_min_mm"] - under_blocks - block_h < floor:
        raise ValueError("the end mill's tip does not pass clear over the edge blocks")
    if (
        p["spoil_plate_bought_width_mm"] - under_blocks - block_h
        > RIGID_REACH_MAX_MM + 1e-6
    ):
        raise ValueError(
            "the spoil plate's edge stands more than 1 in over the edge blocks"
        )
    if (
        p["spoil_plate_length_mm"] - 2 * p["edge_block_along_mm"]
    ) / 2 > RIGID_REACH_MAX_MM + 1e-6:
        raise ValueError(
            "the spoil plate's ends stand more than 1 in past the edge blocks"
        )
    jaw_w = p["vise_jaw_width_mm"]
    jaw_x0 = (p["blank_length_in"] * IN - jaw_w) / 2
    _agree(plan, "jaw_start_mm", jaw_x0)

    # The 1/2 in end mill: face B, then the pockets' slot and its arc round
    # the hub, which keeps a frame of the blank standing beside it.
    em = _shop_tool(plan, shop, "em-half")["diameter_mm"]
    r = em / 2
    _agree(plan, "face_cutter_dia_mm", em)
    # Face B and the two pockets run on one cutter; the pockets share one
    # setting. The tool table prints the flutes of face B's setting.
    face_rpm, face_feed = _setting(plan, shop, "face b")
    em_rpm, em_feed = _setting(plan, shop, "pocket b")
    if _setting(plan, shop, "pocket a") != (em_rpm, em_feed):
        raise ValueError("'pocket a' runs at another setting than 'pocket b'")
    em_flutes = shop["settings"][_op_with_cut(plan, "face b")[0]["settings"]]["flutes"]
    woc = _cut(plan, "face b", "radial_woc_mm")
    if r - g["bar_half"] < 1.0 or r < g["tip_r"] + 1.0:
        raise ValueError(
            "the slot does not reach 1 mm past the bar's edges and its tip"
        )
    arc_r = g["hub_r"] + r
    arc_deg = math.degrees(
        math.asin((pitch / 2 - r - p["pocket_frame_min_mm"]) / arc_r)
    )
    _agree(plan, "pocket_arc_deg", arc_deg)
    x_out = p["blank_length_max_mm"] + r + APPROACH_MM
    level_max = p["pocket_level_max_mm"]
    for name, depth in (("pocket b", hub_t - floor_b), ("pocket a", hub_t - floor_a)):
        rough = depth - p["pocket_finish_mm"]
        step = rough / math.ceil(rough / level_max - 1e-9)
        if not math.isclose(
            _cut(plan, f"{name} rough", "axial_doc_mm"), step, abs_tol=1e-3
        ):
            raise ValueError(
                f"'{name} rough' axial_doc_mm is not its level, {step:.4f}"
            )
        if not math.isclose(
            _cut(plan, name, "axial_doc_mm"), p["pocket_finish_mm"], abs_tol=1e-6
        ):
            raise ValueError(f"'{name}' axial_doc_mm is not process.pocket_finish_mm")
    # Rough levels to the finish stock above each floor, then the floor.
    finish = p["pocket_finish_mm"]
    levels_b = _levels(hub_t, floor_b + finish, level_max) + [floor_b]
    levels_a = _levels(hub_t, floor_a + finish, level_max) + [floor_a]

    # The 1/8 in end mill's rings into the bar-to-hub roots.
    e8 = _shop_tool(plan, shop, "em-eighth")["diameter_mm"]
    r8 = e8 / 2
    _agree(plan, "eighth_cutter_dia_mm", e8)
    # The roots themselves: the outline's offset path leaves each at the
    # cutter's own radius, which must lie in the drawing's printed band.
    root_band = g["root_corner_r"]
    if not root_band[0] <= r8 <= root_band[1]:
        raise ValueError(
            f"the 1/8 in end mill's radius {r8:.4f} is outside the root "
            f"corners' band {root_band}"
        )
    e8_rpm, e8_feed = _setting(plan, shop, "rings b")
    for name in ("rings a", "hub above web", "waste beside bar", "outline", "outline hub", "tabs off"):
        if _setting(plan, shop, name) != (e8_rpm, e8_feed):
            raise ValueError(f"'{name}' runs at another setting than 'rings b'")
    plunge8 = p["eighth_plunge_feed_per_min_mm"]
    rings = [g["hub_r"] + r8, p["ring_outer_radius_mm"]]
    ring_deg = p["ring_half_angle_deg"]
    junction_deg = math.degrees(
        math.atan2(g["bar_half"], math.sqrt(g["hub_r"] ** 2 - g["bar_half"] ** 2))
    )
    if rings[0] + r8 < rings[1] - r8:
        raise ValueError("the two rings leave a strip between them")
    if rings[1] + r8 < g["bar_half"] / math.sin(math.radians(arc_deg)):
        raise ValueError(
            "the rings do not reach the slot arc's sweep at the bar's edge"
        )
    if ring_deg < junction_deg + 2.0:
        raise ValueError("the rings stop short of the bar-to-hub roots")
    if (
        rings[1] * math.sin(math.radians(ring_deg)) + r8
        > pitch / 2 - p["pocket_frame_min_mm"]
    ):
        raise ValueError("the outer ring cuts into the blank's frame")
    if rings[0] < arc_r - r:
        raise ValueError("the rings' start is not in the slot")
    ring_levels_b = _levels(hub_t, floor_b, p["ring_level_max_mm"])
    ring_levels_a = _levels(hub_t, floor_a, p["ring_level_max_mm"])

    # Holes: spot under each drill, drill through into the spoil plate; the F
    # drill opens each D bore to the drawing's drill size.
    tools = {
        k: _shop_tool(plan, shop, k)["diameter_mm"] for k in CAM_TOOLS if k != "spot"
    }
    holes = g["holes"]
    bore = holes["fulcrum_bore"]["dia"]
    if not bore[0] - 1e-3 <= tools["drill-f"] <= bore[1]:
        raise ValueError("the F drill is outside the bore's band")
    if not tools["drill-d"] < tools["drill-f"]:
        raise ValueError("the D drill is not under the F drill")
    for key, hole in (("drill-47", "bar_pin_hole"), ("drill-21", "spring_hole")):
        band = holes[hole]["dia"]
        if not band[0] - 1e-3 <= tools[key] <= band[1]:
            raise ValueError(f"the {key} is outside {hole}'s band {band}")
    spot_dia = p["spot_dia_mm"]
    if spot_dia >= tools["drill-47"]:
        raise ValueError("the spot is not under the #47: it would chamfer the hole")
    spot_depth = _spot_depth(spot_dia)
    past = p["drill_past_mm"]
    tips = {
        k: -(past + _point(tools[k]))
        for k in ("drill-47", "drill-21", "drill-d", "drill-f")
    }
    _agree(plan, "drill_d_tip_mm", tips["drill-d"])
    _agree(plan, "drill_f_tip_mm", tips["drill-f"])
    if plate_t_min < -min(tips.values()) + 3.0:
        raise ValueError(
            "the drills' points come within 3 mm of the spoil plate's bottom"
        )
    speeds = {
        key: _setting(plan, shop, cut)
        for key, cut in (
            ("bore_spot", "bore spot"),
            ("bore_drill", "bore drill"),
            ("bore_open", "bore open"),
            ("holes_spot", "holes spot"),
            ("drill_47", "pin hole drill"),
            ("drill_21", "spring hole drill"),
        )
    }
    # One centre-drill section spots the bores and the holes (#4598): one
    # speed for both cuts, or the section would need two.
    if speeds["bore_spot"] != speeds["holes_spot"]:
        raise ValueError("'holes spot' runs at another speed than 'bore spot'")
    # A drill fed in one go (peck = "none") is one peck the hole's depth.
    pecks = {
        key: (lambda peck: peck["step_mm"] if isinstance(peck, dict) else 1e3)(
            _op_with_cut(plan, cut)[0]["peck"]
        )
        for key, cut in (
            ("bore_drill", "bore drill"),
            ("bore_open", "bore open"),
            ("drill_47", "pin hole drill"),
            ("drill_21", "spring hole drill"),
        )
    }

    # The outline: the 1/8 in end mill round each lever on its tabs, from
    # the hub's face to through the plate's near face into the spoil plate.
    through = p["outline_through_mm"]
    # Above the plate, before the outline: round the hub in levels, then once
    # round the bar, whose slot leaves the waste beside it at full height. Then
    # the whole outline over the plate's thickness (below it the bar is
    # pocketed), and round the hub alone below it, to .010 into the spoil plate.
    step = p["outline_level_max_mm"]
    out_levels = _levels(floor_a, offset - through, step)
    clear_levels = _levels(hub_t, floor_a, step)
    hub_levels = _levels(offset, -through, step)
    tab_t = p["tab_thickness_mm"]
    tab_top = offset + tab_t
    _agree(plan, "tab_top_mm", tab_top)
    tab_half = (p["tab_width_mm"] + e8) / 2
    start_x = p["outline_start_x_mm"]
    # Bar tabs alternate top and bottom edges; the hub's tab is at its far
    # (-X) side, on the spoil plate. Spaced so no stretch of the lever between tabs, nor its tip
    # past the last, bends past the finish limit under the cut (prechips).
    tab_list = [
        ("top", p["tab_top_1_x_mm"]),
        ("bottom", p["tab_bottom_1_x_mm"]),
        ("top", p["tab_top_2_x_mm"]),
        ("bottom", p["tab_bottom_2_x_mm"]),
        ("top", p["tab_top_3_x_mm"]),
        ("bottom", p["tab_bottom_3_x_mm"]),
    ]
    tx = g["tangent"][0]
    for side, x in tab_list:
        if abs(x - start_x) < tab_half + r8:
            raise ValueError("a tab lies at the outline's start")
        if not g["hub_r"] + r8 + tab_half < x < tx - tab_half:
            raise ValueError(f"the tab at x {x:g} is off the bar's straight edges")
        if abs(x - g["taper_start"]) < tab_half:
            raise ValueError(f"the tab at x {x:g} straddles the taper's corner")
    tab_stations = sorted([hub_x - g["hub_r"]] + [hub_x + x for _side, x in tab_list])
    for k, station in enumerate(tab_stations, 1):
        _agree(plan, f"tab_station_{k}_mm", station)
    # The tabs milled off after the hubs: both on the bar's parallel edges,
    # on the outline's own path from lead to lead past the tab.
    reach = tab_half + p["tab_cut_lead_mm"]
    first, second = int(p["tab_milled_1"]), int(p["tab_milled_2"])
    if not 1 < first < second - 1 < len(tab_stations) - 1:
        raise ValueError("tab_milled_1 and tab_milled_2 are not two nonadjacent tabs between the end tabs")
    milled = []
    for station in (tab_stations[first - 1], tab_stations[second - 1]):
        side, x = next(t for t in tab_list if abs(hub_x + t[1] - station) < 1e-6)
        if not g["hub_r"] + r8 + reach < x < g["taper_start"] - reach:
            raise ValueError(f"the milled tab at x {x:g} is not on the bar's parallel edges")
        milled.append((side, x))
    tab_levels = _levels(tab_top, offset - through, p["tab_cut_level_max_mm"])
    _agree(plan, "tab_cut_level_mm", tab_top - tab_levels[0])
    _agree(plan, "lever_start_mm", hub_x - g["hub_r"])
    _agree(plan, "lever_end_mm", hub_x + lever_end)

    def edge_y(x: float) -> float:
        """The bar's top edge at ``x`` from the hub's centre."""
        if x <= g["taper_start"]:
            return g["bar_half"]
        run = (x - g["taper_start"]) / (tx - g["taper_start"])
        return g["bar_half"] - run * (g["bar_half"] - g["tangent"][1])

    names = {tool["id"]: tool["name"] for tool in plan["tools"]}
    numbers = {
        tool["id"]: n
        for n, tool in enumerate((x for x in plan["tools"] if x["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # Frames (model point p -> axes · (p - origin)): side B up turns the
    # lever about X onto its A face; side A up is the model's own axes on
    # the B face. Both put blank 0's hub at (hub_x, -pitch/2).
    hub_half = features["features"]["hub_far_face"]["plane"]["value"]
    frames = {
        "b": {
            "origin": [-hub_x, -pitch / 2, hub_half],
            "axes": [[1, 0, 0], [0, -1, 0], [0, 0, -1]],
        },
        "a": {
            "origin": [-hub_x, pitch / 2, -hub_half],
            "axes": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        },
    }
    stock_b = ((0.0, p["blank_length_max_mm"]), (-load, 0.0), (0.0, t_max))
    stock = ((0.0, p["blank_length_max_mm"]), (-load, 0.0), (0.0, hub_t))

    clear_raw, clear = t_max + CLEAR_MM, hub_t + CLEAR_MM
    safe = _r(hub_t + SAFE_MM)

    # Face B: zigzag along X across the load from the fixed jaw, each row
    # biting at most the plan's width, past both blank ends, the end mill's
    # flat end (inside its corner chamfer) 0.5 mm past both sides.
    import _cam_face

    overhang = 0.5
    em_corner = _cam_face.corner_mm(next(t["ref"] for t in plan["tools"] if t["id"] == "em-half"))
    rows = _cam_face.stations((-load, 0.0), r, em_corner, woc, overhang)
    x_a, x_b = -r - APPROACH_MM, x_out
    face = [f"G0 Z{_r(clear_raw):.3f}", f"G0 {_xy(x_a, rows[0])}"]
    face += [f"G0 Z{_r(t_max + SAFE_MM):.3f}", f"G1 Z{_r(hub_t):.3f} F{{feed}}"]
    for k, y in enumerate(rows):
        if k:
            face.append(f"G1 Y{_r(y):.3f} F{{feed}}")
        face.append(f"G1 X{_r(x_b if k % 2 == 0 else x_a):.3f} F{{feed}}")
    face.append(f"G0 Z{_r(clear_raw):.3f}")

    def pocket(levels: list[float]) -> list[str]:
        lines = []
        for h in hubs:
            for z in levels:
                arc0 = (h[0] + arc_r, h[1])
                up, down = _polar(h, arc_r, arc_deg), _polar(h, arc_r, -arc_deg)
                lines += [
                    f"G0 Z{_r(clear):.3f}",
                    f"G0 {_xy(x_out, h[1])}",
                    f"G0 Z{safe:.3f}",
                    f"G1 Z{_r(z):.3f} F{{feed}}",
                    f"G1 {_xy(*arc0)} F{{feed}}",
                    _arc("G3", arc0, up, h),
                    _arc("G2", up, down, h),
                    _arc("G3", down, arc0, h),
                    f"G0 Z{_r(clear):.3f}",
                ]
        return lines

    def ring_lines(levels: list[float]) -> list[str]:
        lines = []
        for h in hubs:
            for z in levels:
                for radius in rings:
                    a0 = (h[0] + radius, h[1])
                    up, down = _polar(h, radius, ring_deg), _polar(h, radius, -ring_deg)
                    lines += [
                        f"G0 Z{_r(clear):.3f}",
                        f"G0 {_xy(*a0)}",
                        f"G0 Z{safe:.3f}",
                        f"G1 Z{_r(z):.3f} F{{feed}}",
                        _arc("G3", a0, up, h),
                        _arc("G2", up, down, h),
                        _arc("G3", down, a0, h),
                        f"G0 Z{_r(clear):.3f}",
                    ]
        return lines

    bore_xy = [h for h in hubs]
    pin_xy = [(h[0] + holes["bar_pin_hole"]["x"], h[1]) for h in hubs]
    spring_xy = [(h[0] + holes["spring_hole"]["x"], h[1]) for h in hubs]

    # The outline and its tabs, lever by lever.
    elements: list[dict[str, Any]] = []
    tabs: list[dict[str, Any]] = []
    outline: list[str] = []
    hub_elements: list[dict[str, Any]] = []
    hub_tabs: list[dict[str, Any]] = []
    outline_hub: list[str] = []
    clear_waste: list[str] = []
    milled_elements: list[dict[str, Any]] = []
    milled_lines: list[str] = []
    for k, h in enumerate(hubs):
        els, path = _outline(g, h, r8, f"lever {k + 1}")
        elements += els
        lever_tabs = []
        for side, x in tab_list:
            sign = 1.0 if side == "top" else -1.0
            edge = edge_y(x)
            y_span = sorted(
                (h[1] + sign * (edge - 1.0), h[1] + sign * (edge + r8 + 1.0))
            )
            lever_tabs.append(
                {
                    "name": f"lever {k + 1} {side} x{x:g}",
                    "x": (h[0] + x - tab_half, h[0] + x + tab_half),
                    "y": tuple(y_span),
                }
            )
        hub_deg = math.degrees(math.asin(tab_half / path["big"]))
        for box in lever_tabs:
            box.update(top=tab_top, floor=offset, thickness=tab_t)
        # The hub reaches the spoil plate, so its tab stands on it: the laps
        # below the plate's near face would cut one level with the bar's.
        hub_tab = {
            "name": f"lever {k + 1} hub",
            "deg": hub_deg,
            "x": (h[0] - path["big"] - 1.0, h[0] - g["hub_r"] + 1.0),
            "y": (h[1] - tab_half, h[1] + tab_half),
            "top": tab_t,
            "floor": 0.0,
            "thickness": tab_t,
        }
        box_keys = ("name", "x", "y", "top", "floor", "thickness")
        tabs += [{key: box[key] for key in box_keys} for box in lever_tabs]
        hub_tabs.append({key: hub_tab[key] for key in box_keys})
        start = (h[0] + start_x, 2 * h[1] - path["j"][1])
        outline += [
            f"G0 Z{_r(clear):.3f}",
            f"G0 {_xy(*start)}",
            f"G0 Z{safe:.3f}",
            f"G1 Z{_r(floor_a + SAFE_MM):.3f} F{{feed}}",
        ]
        for z in out_levels:
            outline.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
            outline += _lap(h, path, start, z, lever_tabs)
        outline.append(f"G0 Z{_r(clear):.3f}")
        hub_elements += [e for e in els if " hub " in e["name"]]
        mirror_j = (path["j"][0], 2 * h[1] - path["j"][1])
        for z in hub_levels:
            outline_hub += [
                f"G0 Z{_r(clear):.3f}",
                f"G0 {_xy(*path['j'])}",
                f"G0 Z{safe:.3f}",
                f"G1 Z{_r(z):.3f} F{{feed}}",
                *_hub_lap(h, path, z, hub_tab),
            ]
        outline_hub.append(f"G0 Z{_r(clear):.3f}")
        for z in clear_levels:
            clear_waste += [
                f"G0 Z{_r(clear):.3f}",
                f"G0 {_xy(*path['j'])}",
                f"G0 Z{safe:.3f}",
                f"G1 Z{_r(z):.3f} F{{feed}}",
                *_hub_lap(h, path, z),
            ]
        clear_waste += _bar_lap(h, path, mirror_j, clear_levels[-1], [])
        clear_waste.append(f"G0 Z{_r(clear):.3f}")
        for side, x in milled:
            # Anticlockwise: the bottom edge runs toward +X, the top toward -X.
            sign = 1.0 if side == "bottom" else -1.0
            a, b = h[0] + x - sign * reach, h[0] + x + sign * reach
            edge, path_y = h[1] - sign * g["bar_half"], h[1] - sign * (g["bar_half"] + r8)
            milled_elements.append(
                {
                    "name": f"lever {k + 1} {side} tab x{x:g}",
                    "start": (a, edge),
                    "end": (b, edge),
                    "tol": OUTLINE_TOL_MM,
                }
            )
            # Lifted clear between levels, so every pass runs the outline's way.
            for z in tab_levels:
                milled_lines += [
                    f"G0 Z{_r(clear):.3f}",
                    f"G0 {_xy(a, path_y)}",
                    f"G0 Z{safe:.3f}",
                    f"G1 Z{_r(z):.3f} F{{feed}}",
                    f"G1 {_xy(b, path_y)} F{{feed}}",
                ]
            milled_lines.append(f"G0 Z{_r(clear):.3f}")

    def job(
        key,
        label,
        tool,
        dia,
        shape,
        rpm,
        feed,
        plunge,
        frame,
        stock_box,
        lines,
        flutes=None,
        tip=None,
    ):
        return {
            "tool": tool,
            "dia": dia,
            "shape": shape,
            "flutes": flutes,
            "tip_angle": tip,
            "rpm": rpm,
            "feed": feed,
            "plunge": plunge,
            "frame": frame,
            "label": label,
            "stock": stock_box,
            "ops": [[key, label, lines]],
        }

    sp_rpm, sp_feed = speeds["bore_spot"]
    bd_rpm, bd_feed = speeds["bore_drill"]
    bo_rpm, bo_feed = speeds["bore_open"]
    d47_rpm, d47_feed = speeds["drill_47"]
    d21_rpm, d21_feed = speeds["drill_21"]
    centre = CENTRE_DRILL["point_deg"]
    jobs = [
        job(
            "face_b",
            "face B",
            "em-half",
            em,
            "endmill",
            face_rpm,
            face_feed,
            face_feed,
            "b",
            stock_b,
            face,
            em_flutes,
        ),
        job(
            "pocket_b",
            "pocket B",
            "em-half",
            em,
            "endmill",
            em_rpm,
            em_feed,
            em_feed,
            "b",
            stock,
            pocket(levels_b),
            em_flutes,
        ),
        job(
            "rings_b",
            "rings B",
            "em-eighth",
            e8,
            "endmill",
            e8_rpm,
            e8_feed,
            e8_feed,
            "b",
            stock,
            ring_lines(ring_levels_b),
            3,
        ),
        job(
            "spots",
            "spot the bores, the pin and the spring holes",
            "spot",
            CENTRE_DRILL["body_mm"],
            "drill",
            sp_rpm,
            sp_feed,
            sp_feed,
            "b",
            stock,
            [
                ln
                for xy in bore_xy
                for ln in _spot(xy, hub_t, hub_t - spot_depth, clear)
            ]
            + [
                ln
                for xy in pin_xy + spring_xy
                for ln in _spot(xy, floor_b, floor_b - spot_depth, clear)
            ],
            tip=centre,
        ),
        job(
            "bore_drill",
            "drill the bores D",
            "drill-d",
            tools["drill-d"],
            "drill",
            bd_rpm,
            bd_feed,
            bd_feed,
            "b",
            stock,
            [
                ln
                for xy in bore_xy
                for ln in _pecked(
                    xy, hub_t, tips["drill-d"], pecks["bore_drill"], clear
                )
            ],
            tip=DRILL_POINT_DEG,
        ),
        job(
            "bore_open",
            "open the bores F",
            "drill-f",
            tools["drill-f"],
            "drill",
            bo_rpm,
            bo_feed,
            bo_feed,
            "b",
            stock,
            [
                ln
                for xy in bore_xy
                for ln in _pecked(xy, hub_t, tips["drill-f"], pecks["bore_open"], clear)
            ],
            tip=DRILL_POINT_DEG,
        ),
        job(
            "drill_47",
            "drill the pin holes #47",
            "drill-47",
            tools["drill-47"],
            "drill",
            d47_rpm,
            d47_feed,
            d47_feed,
            "b",
            stock,
            [
                ln
                for xy in pin_xy
                for ln in _pecked(
                    xy, floor_b, tips["drill-47"], pecks["drill_47"], clear
                )
            ],
            tip=DRILL_POINT_DEG,
        ),
        job(
            "drill_21",
            "drill the spring holes #21",
            "drill-21",
            tools["drill-21"],
            "drill",
            d21_rpm,
            d21_feed,
            d21_feed,
            "b",
            stock,
            [
                ln
                for xy in spring_xy
                for ln in _pecked(
                    xy, floor_b, tips["drill-21"], pecks["drill_21"], clear
                )
            ],
            tip=DRILL_POINT_DEG,
        ),
        job(
            "pocket_a",
            "pocket A",
            "em-half",
            em,
            "endmill",
            em_rpm,
            em_feed,
            em_feed,
            "a",
            stock,
            pocket(levels_a),
            em_flutes,
        ),
        job(
            "rings_a",
            "rings A",
            "em-eighth",
            e8,
            "endmill",
            e8_rpm,
            e8_feed,
            e8_feed,
            "a",
            stock,
            ring_lines(ring_levels_a) + clear_waste,
            3,
        ),
        job(
            "outline",
            "outline on tabs",
            "em-eighth",
            e8,
            "endmill",
            e8_rpm,
            e8_feed,
            plunge8,
            "a",
            stock,
            outline,
            3,
        ),
        job(
            "outline_hub",
            "round the hubs",
            "em-eighth",
            e8,
            "endmill",
            e8_rpm,
            e8_feed,
            plunge8,
            "a",
            stock,
            outline_hub,
            3,
        ),
        job(
            "tabs_off",
            "mill two tabs off each lever",
            "em-eighth",
            e8,
            "endmill",
            e8_rpm,
            e8_feed,
            e8_feed,
            "a",
            stock,
            milled_lines,
            3,
        ),
    ]

    # Keep-outs: the jaws beside the load from Z0 to their top, the hubs'
    # bosses under the hub face. The jaws stand at the band's high end, the
    # thinnest accepted plate: its box holds the low end's. The work stop's
    # rod, anywhere between the jaws left of X0, from under the plate's top
    # to its highest top plus the clearance the plan promises.
    jaws = [
        _box(
            "moving jaw",
            (jaw_x0, jaw_x0 + jaw_w),
            (-load - JAW_DEPTH_MM, -load),
            jaw_top_max,
        ),
        _box("fixed jaw", (jaw_x0, jaw_x0 + jaw_w), (0.0, JAW_DEPTH_MM), jaw_top_max),
    ]
    holding = jaws + [
        _box(
            "work stop rod",
            (-STOP_REACH_MM, 0.0),
            (-load, 0.0),
            -rod_drop_min + p["stop_clear_min_mm"],
        )
    ]
    bosses = [
        {
            "name": f"hub {k + 1}",
            "centre": [h[0], h[1]],
            "radius": g["hub_r"],
            "z_top": hub_t,
        }
        for k, h in enumerate(hubs)
    ]

    # Points each pocket tool must clear at its floor: along the bar's edges
    # and centre line from the hub to the tip for the slot; round the roots
    # for the rings.
    slot_points, ring_points = [], []
    half = g["bar_half"]
    for h in hubs:
        x = 8.0
        while x < g["taper_start"]:
            slot_points += [[_r(h[0] + x), _r(h[1] + y)] for y in (-half, 0.0, half)]
            x += 8.0
        slot_points.append([_r(h[0] + lever_end), _r(h[1])])
        for deg in (30.0, 35.0, 40.0, 45.0, 50.0):
            for radius in (6.2, 7.0, 8.0, 9.0, 10.0):
                if radius * math.sin(math.radians(deg)) <= half:
                    for sign in (1.0, -1.0):
                        q = _polar(h, radius, sign * deg)
                        ring_points.append([_r(q[0]), _r(q[1])])

    tn = numbers
    expect: list[list[Any]] = []

    def common(name, z_top, tools_loaded, rpms, z_min):
        return [
            [
                name,
                "tool_changes",
                {
                    "z_top": z_top,
                    "tools": tools_loaded,
                    "loads_first": name in LOAD_FIRST_TOOL,
                },
            ],
            [name, "spindle", {"rpm": [[x] for x in rpms]}],
            [name, "pauses", {"z_top": z_top, "count": 0}],
            [name, "depth", {"z_min": _r(z_min)}],
        ]

    name = "ch-channel-lever-01-face-b"
    expect += common(name, t_max, [tn["em-half"]], [face_rpm], hub_t)
    expect += [
        [name, "rapids_clear", {"z_top": t_max}],
        [name, "air_feed", {"z_top": t_max}],
        [
            name,
            "face_passes",
            {
                "z": _r(hub_t),
                "y": [-load, 0.0],
                "max_engagement": woc,
                "radius": r,
                "corner": em_corner,
                "span": p["blank_length_min_mm"],
                "overhang": overhang,
            },
        ],
        [name, "keep_out", {"radius": r, "boxes": holding}],
    ]
    for name, floor, ring_floor in (
        ("ch-channel-lever-02-pocket-b", floor_b, ring_levels_b[-1]),
        ("ch-channel-lever-05-pocket-a", floor_a, ring_levels_a[-1]),
    ):
        expect += common(
            name, hub_t, [tn["em-half"], tn["em-eighth"]], [em_rpm, e8_rpm], floor
        )
        for k, (radius, points, z) in enumerate(
            ((r, slot_points, floor), (r8, ring_points, ring_floor))
        ):
            expect += [
                [f"{name}@{k}", "rapids_clear", {"z_top": hub_t}],
                [f"{name}@{k}", "air_feed", {"z_top": hub_t}],
                [
                    f"{name}@{k}",
                    "cleared",
                    {"points": points, "radius": radius, "z": _r(z)},
                ],
                [
                    f"{name}@{k}",
                    "keep_out",
                    {"radius": radius, "boxes": holding, "circles": bosses},
                ],
            ]
        # Every level reaches the hub's arc and both rings from the slot at
        # 0° and runs out to both ends of the sweep: up anticlockwise, then
        # back clockwise across. The part (the hub, inside the arc and the
        # inner ring; the bar's roots and the frame, outside the outer ring)
        # is on the cutter's left one way and on its right the other, so the
        # half first cut the other way climbs: conventional both ways would
        # need a plunge into uncut metal at the far end of every level, where
        # the slot now enters from the side (#3690). Climb on the chart
        # setting, unmeasured (#3590).
        for k, radius, part in (
            (0, arc_r, "inside"),
            (1, rings[0], "inside"),
            (1, rings[1], "outside"),
        ):
            expect += [
                [
                    f"{name}@{k}",
                    "arcs",
                    {
                        "z_top": hub_t,
                        "centres": hubs,
                        "radius": radius,
                        "part": part,
                        "arc": arc,
                        "cut": "conventional"
                        if (part == "inside") == (arc == "G3")
                        else "climb",
                    },
                ]
                for arc in ("G3", "G2")
            ]
    # Each hole section: its tool, speed and radius, and its holes, each a
    # centre, a bottom and its stock top. The pin and spring holes are in the
    # pocket: its floor is their stock top. The one spot section (#4598)
    # reaches both tops: no rapid under each hole's own top, nor under the
    # hub's face away from the holes; nothing but Z and no feed in air under
    # the hub's face.
    spots = [(xy, hub_t - spot_depth, hub_t) for xy in bore_xy] + [
        (xy, floor_b - spot_depth, floor_b) for xy in pin_xy + spring_xy
    ]
    for name, sections in (
        (
            "ch-channel-lever-03-bore",
            (
                ("spot", sp_rpm, CENTRE_DRILL["body_mm"] / 2, spots),
                (
                    "drill-d",
                    bd_rpm,
                    tools["drill-d"] / 2,
                    [(xy, tips["drill-d"], hub_t) for xy in bore_xy],
                ),
                (
                    "drill-f",
                    bo_rpm,
                    tools["drill-f"] / 2,
                    [(xy, tips["drill-f"], hub_t) for xy in bore_xy],
                ),
            ),
        ),
        (
            "ch-channel-lever-04-holes",
            (
                (
                    "drill-47",
                    d47_rpm,
                    tools["drill-47"] / 2,
                    [(xy, tips["drill-47"], floor_b) for xy in pin_xy],
                ),
                (
                    "drill-21",
                    d21_rpm,
                    tools["drill-21"] / 2,
                    [(xy, tips["drill-21"], floor_b) for xy in spring_xy],
                ),
            ),
        ),
    ):
        expect += common(
            name,
            hub_t,
            [tn[s[0]] for s in sections],
            [s[1] for s in sections],
            min(z for s in sections for _xy, z, _top in s[3]),
        )
        for k, (_tool, _rpm, radius, holes) in enumerate(sections):
            xy = [[_r(x), _r(y)] for (x, y), _z, _top in holes]
            top = max(t for _xy, _z, t in holes)
            expect += [
                [f"{name}@{k}", check, kwargs]
                for check, kwargs in (
                    (
                        "holes",
                        {
                            "centres": [
                                [*c, _r(z)] for c, (_xy, z, _t) in zip(xy, holes)
                            ],
                            "z_bottom": _r(min(z for _xy, z, _t in holes)),
                        },
                    ),
                    (
                        "rapids_clear",
                        {
                            "z_top": top,
                            "open_holes": [
                                [*c, t] for c, (_xy, _z, t) in zip(xy, holes)
                            ],
                        },
                    ),
                    ("vertical_below_top", {"z_top": top}),
                    ("air_feed", {"z_top": top}),
                    ("keep_out", {"radius": radius, "boxes": holding}),
                )
            ]
    name = "ch-channel-lever-06-outline"
    expect += common(name, hub_t, [tn["em-eighth"]], [e8_rpm], out_levels[-1])
    expect += [
        [name, "rapids_clear", {"z_top": hub_t}],
        [name, "air_feed", {"z_top": hub_t}],
        [
            name,
            "outline",
            {
                "elements": elements,
                "z_top": hub_t,
                "passes": [{"offset": r8, "levels": [_r(z) for z in out_levels]}],
                "tabs": tabs,
                "cut": "conventional",
                "part": "left",
            },
        ],
        [name, "keep_out", {"radius": r8, "boxes": holding}],
    ]
    # 05 clears the outline's whole width to the web's far face, so 06's first
    # level meets one level's depth, not the waste at full height (#4750).
    expect += [
        [
            "ch-channel-lever-05-pocket-a@1",
            "cleared",
            {"points": _beside(elements, d), "radius": r8, "z": _r(floor_a)},
        ]
        for d in (OUTLINE_TOL_MM, e8 - OUTLINE_TOL_MM)
    ]
    # ch-channel-lever-07-hub carries on with ch-channel-lever-06-outline's 1/8 in end mill: no M6 at all.
    name = "ch-channel-lever-07-hub"
    expect += common(name, hub_t, [], [e8_rpm], -through)
    expect += [
        [name, "rapids_clear", {"z_top": hub_t}],
        [name, "air_feed", {"z_top": hub_t}],
        [
            name,
            "outline",
            {
                "elements": hub_elements,
                "z_top": hub_t,
                "passes": [{"offset": r8, "levels": [_r(z) for z in hub_levels]}],
                "tabs": hub_tabs,
                "cut": "conventional",
                "part": "left",
            },
        ],
        [name, "keep_out", {"radius": r8, "boxes": holding}],
    ]
    # ch-channel-lever-08-tabs, on the same end mill again: every cut lies on the outline's path
    # across one of the two tabs, so the five that hold the lever stay whole.
    name = "ch-channel-lever-08-tabs"
    expect += common(name, hub_t, [], [e8_rpm], tab_levels[-1])
    expect += [
        [name, "rapids_clear", {"z_top": hub_t}],
        [name, "air_feed", {"z_top": hub_t}],
        [
            name,
            "outline",
            {
                "elements": milled_elements,
                "z_top": hub_t,
                "passes": [{"offset": r8, "levels": [_r(z) for z in tab_levels]}],
                "cut": "conventional",
                "part": "left",
            },
        ],
        [name, "keep_out", {"radius": r8, "boxes": holding}],
    ]

    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        # The rod's keep-out box adds stop_clear_min_mm over its top; the
        # fixtures check takes the real rod, with the shop's own floor.
        overrides={
            name: {"z_shifts": {"work stop rod": -p["stop_clear_min_mm"]}}
            for name, _ops in PROGRAMS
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
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation or manual section}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc,
            f"Channel lever side {key.upper()} up",
            ctx["step"],
            frame["origin"],
            frame["axes"],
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

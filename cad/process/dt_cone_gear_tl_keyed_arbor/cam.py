"""FreeCAD CAM recipe for MHA-DT-03-TL-03, the keyed cone gear cutting arbor:
its witness flat and its keyseat, cut to the key.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The arbor's length,
stations, diameters, the keyseat's S band, end set and key clearance and the
witness flat's across and length come from the feature export; the vise, the
parallel, the grip's place along the jaws, the levels, the widths and the
cutters' projections from ``plan.toml`` ``[parameters]`` and
``milling_cuts``; the cutters' diameters and flutes from ``shop/``. Every
path is written here (``rt.custom``). Typed here, because neither record
carries them: the safe and clearance heights, the vise jaws' depth (keep-out
shapes only), the small end mill's slotting depth per level and the walls
programs' widths (the key's band in .0005 steps).

Route (``plan.toml``): the arbor, turned in one chucking, lies along the vise
jaws on one 1-3/8 in parallel on edge (rule T-grip, owner ruling 2026-12-12:
the witness flat, the cut at the jaws, at least 1/8 in over the jaw tops, on
the owned parallel that leaves the least such air), the jaws gripping only
its Ø.61 grip, over its middle, the neck, seat and thread between them clear
of them. dt-cone-gear-tl-keyed-arbor-01-flat
mills the witness flat on the grip's top with the 1/4 end mill, entering in
the air over the neck. dt-cone-gear-tl-keyed-arbor-02-keyseat roughs the
keyseat with the 1.00 mm end mill, a contour round the slot under its
narrowest key at each level, every level entered in the air over the pilot
through the seat's end. Each walls program (03 to 08) runs the same contour
down the keyseat's step-down levels to the floor, its width one .0005 step
wider: the operator runs the one for the miked key, then the next until the
key slides in with no shake (note 1: cut to the key, .0000-.0005).

Work frame (G54): X0 the thread end, +X toward it along the axis; Y0 the
axis, +Y toward the fixed jaw; Z0 the seat's top over the axis.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "dt_cone_gear_tl_keyed_arbor"
COMMENT = "MHA-DT-03-TL-03 keyed cone gear cutting arbor"
IN = 25.4
# The walls programs' widths (in): the key MHA-DT-03-TL-06's .0625 -.002 band
# in .0005 steps, one more for a cutter running small (plan wall_width_*_in).
WALL_WIDTHS_IN = (0.0605, 0.061, 0.0615, 0.062, 0.0625, 0.063)


def _walls_program(width_in: float) -> str:
    return f"walls_{round(width_in * 10000):04d}"


def _walls_name(index: int, width_in: float) -> str:
    return f"dt-cone-gear-tl-keyed-arbor-{index + 3:02d}-walls-{round(width_in * 10000):04d}"


# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cone-gear-tl-keyed-arbor-01-flat", ("flat",)),
    ("dt-cone-gear-tl-keyed-arbor-02-keyseat", ("keyseat",)),
    ("dt-cone-gear-tl-keyed-arbor-03-walls-0605", ("walls_0605",)),
    ("dt-cone-gear-tl-keyed-arbor-04-walls-0610", ("walls_0610",)),
    ("dt-cone-gear-tl-keyed-arbor-05-walls-0615", ("walls_0615",)),
    ("dt-cone-gear-tl-keyed-arbor-06-walls-0620", ("walls_0620",)),
    ("dt-cone-gear-tl-keyed-arbor-07-walls-0625", ("walls_0625",)),
    ("dt-cone-gear-tl-keyed-arbor-08-walls-0630", ("walls_0630",)),
)
if PROGRAMS[2:] != tuple(
    (_walls_name(k, w), (_walls_program(w),)) for k, w in enumerate(WALL_WIDTHS_IN)
):
    raise AssertionError("PROGRAMS' walls programs are not WALL_WIDTHS_IN's")
# 01 and 02 load their own end mill (M6, the tool setter); the walls
# programs run on the 1.00 mm end mill 02 left touched off.
LOAD_FIRST_TOOL = (
    "dt-cone-gear-tl-keyed-arbor-01-flat",
    "dt-cone-gear-tl-keyed-arbor-02-keyseat",
)
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these.
CAM_TOOLS = ("em-quarter", "em-one")
# The descent starts this far above the stock under it: real G0 brings the
# cutter to it.
SAFE_MM = 1.0
# Moves to and from the cuts run this far above the jaw tops or the grip's
# top, whichever stands higher.
CLEAR_MM = 5.0
# Keep-outs: each vise jaw's depth away from the grip it holds.
JAW_DEPTH_MM = IN
# The .0394 end mill's depth per level, a share of its diameter: the maker's
# chart for its chip load (shop record endmills-1mm-2fl, Kodiak micro end
# mills, low alloy steels) slots at most 15 % of D deep and profiles at most
# 35 % of D deep.
LEVEL_FRACTION = 0.15
WALL_LEVEL_FRACTION = 0.35
# The roughing contour's width under the narrowest key, so the first walls
# program takes at least .0005 a side.
ROUGH_UNDER_MM = 0.001 * IN
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task when the vise setup's parallel is not the rule's pick.
ENFORCE_GRIP = True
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
    """(rpm, mm/min) the plan authors on the cut; its operation prints the same
    rpm."""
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


def _plane(features: dict[str, Any], name: str) -> float:
    plane = features[name]["plane"]
    if plane["frame"] != "model" or plane["axis"] != "z":
        raise ValueError(f"{name}: expected a model Z plane")
    return float(plane["value"])


def _mid(band: list[float]) -> float:
    return (band[0] + band[1]) / 2


def _contour(
    entry_x: float, end_x: float, offset: float, levels: list[float], clear: float
) -> list[str]:
    """The slot's cutter-centre contour ``offset`` each side of the axis at
    each level: down in the air at ``entry_x`` on the -Y wall, along it to
    the end radius's centre ``end_x``, round the end (``G2``) and back along
    the +Y wall: the wall on the cutter's left, conventional with a clockwise
    spindle. Each level after the first starts from the entry again."""
    ex, cx, o = _r(entry_x), _r(end_x), _r(offset)
    lines = [f"G0 Z{_r(clear):.3f}", f"G0 X{ex:.3f} Y{-o:.3f}", f"G0 Z{_r(SAFE_MM):.3f}"]
    for k, z in enumerate(levels):
        if k:
            lines += [f"G0 Z{_r(SAFE_MM):.3f}", f"G0 X{ex:.3f} Y{-o:.3f}"]
        lines += [
            f"G1 Z{_r(z):.3f} F{{plunge}}",
            f"G1 X{cx:.3f} F{{feed}}",
            f"G2 X{cx:.3f} Y{o:.3f} I0.000 J{o:.3f} F{{feed}}",
            f"G1 X{ex:.3f} F{{feed}}",
        ]
    lines.append(f"G0 Z{_r(clear):.3f}")
    return lines


def _flat(
    entry_x: float, end_x: float, pass_y: float, z: float, clear: float
) -> list[str]:
    """The witness flat: down in the air over the neck at ``entry_x``, along
    -``pass_y`` to the flat's end, across to +``pass_y`` (its end wall,
    straight, the passes wide enough that the cutter's corners round only
    past the flat's edges) and back over the neck; then over to the axis and
    once more to the end and back for the middle."""
    ex, cx, y = _r(entry_x), _r(end_x), _r(pass_y)
    return [
        f"G0 Z{_r(clear):.3f}",
        f"G0 X{ex:.3f} Y{-y:.3f}",
        f"G0 Z{_r(z + SAFE_MM):.3f}",
        f"G1 Z{_r(z):.3f} F{{plunge}}",
        f"G1 X{cx:.3f} F{{feed}}",
        f"G1 Y{y:.3f} F{{feed}}",
        f"G1 X{ex:.3f} F{{feed}}",
        f"G1 Y0.000 F{{feed}}",
        f"G1 X{cx:.3f} F{{feed}}",
        f"G1 X{ex:.3f} F{{feed}}",
        f"G0 Z{_r(clear):.3f}",
    ]


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    f = features["features"]
    p = plan["parameters"]

    # The arbor along its axis (model Z from the grip end) and the work
    # frame's X (from the thread end).
    if not math.isclose(_plane(f, "grip_end"), 0.0, abs_tol=1e-9):
        raise ValueError("grip_end: expected the model's Z0")
    length = _plane(f, "thread_end")
    _agree(plan, "arbor_length_mm", length)
    shoulder_x = _plane(f, "shoulder") - length
    seat_end_x = _plane(f, "seat_end") - length
    pilot_end_x = _plane(f, "pilot_end") - length
    grip_r = f["grip"]["nominal_dia"] / 2
    grip_len = f["grip"]["length_nominal"]
    grip_end_x = -length
    step_x = grip_end_x + grip_len  # the grip's step to the neck
    seat_r = f["seat"]["nominal_dia"] / 2
    pilot_top = f["pilot"]["dia"][1] / 2 - seat_r
    neck_top = p["neck_inprocess_max_in"] * IN / 2 - seat_r
    if p["neck_inprocess_max_in"] * IN > f["neck"]["dia"][1] + 1e-9:
        raise ValueError("neck_inprocess_max_in is over the neck's band")
    grip_top = grip_r - seat_r

    # The vise (rule T-grip, the plan's Setup 4 parameters): the grip
    # centred along the jaws on its parallel, the jaws holding it over its
    # middle and as deep as the shop's vise limits want, the jaw tops over Z0
    # (under it: the jaws stand under the seat's top).
    width = p["vise_jaw_width_mm"]
    _agree(plan, "grip_inset_mm", (width - grip_len) / 2)
    jaw_left = grip_end_x - p["grip_inset_mm"]
    jaw_grip = p["vise_jaw_height_mm"] - p["parallel_height_mm"]
    _agree(plan, "jaw_grip_mm", jaw_grip)
    if jaw_grip < grip_r + 1e-6:
        raise ValueError("parallel_height_mm: the grip's middle stands over the jaw tops: the jaws would lift it")
    limits = shop["limits"]
    if jaw_grip < max(limits["vise_grip_min_mm"], limits["vise_grip_fraction_min"] * 2 * grip_r) - 1e-6:
        raise ValueError("parallel_height_mm: the jaws grip the grip less than the shop's vise limits")
    jaw_top = jaw_grip - grip_r - seat_r
    _agree(plan, "jaw_top_over_seat_mm", jaw_top)
    top = max(jaw_top, grip_top)
    clear = top + CLEAR_MM
    jaws = [
        _box("fixed jaw", (jaw_left, jaw_left + width), (grip_r, grip_r + JAW_DEPTH_MM), jaw_top),
        _box("moving jaw", (jaw_left, jaw_left + width), (-grip_r - JAW_DEPTH_MM, -grip_r), jaw_top),
    ]

    # Y0's centre-find on the seat (Reading a size, X0 midway): the probe's
    # ball lowered beside the seat at the touch height clears the seat and
    # the jaw, touches the seat (not the jaw), and the far side's move lands
    # it as far out as the near one. The near side's widget zero puts that
    # side at Y0, a probe radius past the ball's centre at the trigger, so
    # the axis stands at touch_y less the probe radius in that frame. After
    # each touch the Zero tab backs the ball off the seat by its retraction,
    # toward the jaw: that too clears the least grip's jaw. These treat the
    # jaws as standing over the ball; on the rule's parallel their tops stand
    # under the ball's bottom besides.
    ball_r = p["probe_ball_dia_mm"] / 2
    reach = seat_r + ball_r
    lift = seat_r + p["centre_touch_z_mm"] + ball_r  # the ball's centre over the axis
    if not 0.0 < lift < reach:
        raise ValueError("centre_touch_z_mm: the ball does not meet the seat's side")
    touch_y = math.sqrt(reach**2 - lift**2)
    lower_y = p["centre_touch_y_mm"]
    jaw_y = f["grip"]["dia"][0] / 2  # the least grip's jaw face from the axis
    if math.hypot(lift, lower_y) - reach < 0.25:
        raise ValueError("centre_touch_y_mm: the ball comes down within .25 mm of the seat")
    if jaw_y - (lower_y + ball_r) < 0.5:
        raise ValueError("centre_touch_y_mm: the ball comes down within .5 mm of a jaw")
    if jaw_y - (touch_y + p["zero_retract_mm"] + ball_r) < 0.5:
        raise ValueError("centre_touch_z_mm: the Zero tab's back-off brings the ball within .5 mm of a jaw")
    _agree(plan, "centre_far_y_mm", touch_y + lower_y - p["probe_radius_mm"])
    # X0's touch on the thread end: the ball's equator at the axis's height.
    _agree(plan, "probe_x_touch_z_mm", -(seat_r + ball_r))

    # The tools.
    quarter = _shop_tool(plan, shop, "em-quarter")
    one = _shop_tool(plan, shop, "em-one")
    dq, d1 = quarter["diameter_mm"], one["diameter_mm"]
    if not math.isclose(_cut(plan, "flat", "cutter_dia_mm"), dq, abs_tol=1e-6):
        raise ValueError("'flat' cutter_dia_mm is not the 1/4 end mill's diameter")
    for cut in ("keyseat", "walls"):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), d1, abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not the 1.00 mm end mill's diameter")

    # The witness flat: its across from the grip's far side, so its plane
    # stands across - grip radius from the axis; from the flat's end to the
    # grip's step, run on over the neck (under the flat in process).
    flat = f["flat_witness"]
    flat_z = flat["across_nominal"] - grip_r - seat_r
    _agree(plan, "flat_z_mm", flat_z)
    if neck_top > flat_z - 1e-6:
        raise ValueError("the neck stands to the flat's plane: the cutter's way in cuts it")
    flat_far_x = step_x - flat["length_nominal"]
    flat_end_x = flat_far_x + dq / 2
    flat_entry_x = p["flat_entry_x_mm"]
    if not (step_x + dq / 2 <= flat_entry_x <= shoulder_x - dq / 2):
        raise ValueError("flat_entry_x_mm: the 1/4 end mill does not come down wholly over the neck")
    pass_y = p["flat_pass_y_mm"]
    half_chord = math.sqrt(grip_r**2 - (flat["across_nominal"] - grip_r) ** 2)
    if pass_y + dq / 2 < half_chord or pass_y - dq / 2 > dq / 2:
        raise ValueError("flat_pass_y_mm: the passes do not cover the flat's width")
    if pass_y + dq / 2 > grip_r - 0.5:
        raise ValueError("flat_pass_y_mm: the 1/4 end mill runs within .5 mm of a jaw")
    # The cutter's corner rounds the flat's end past the outer passes: at the
    # flat's edges its length still holds the printed band.
    beyond = max(half_chord - pass_y, 0.0)
    edge_length = step_x - (flat_end_x - math.sqrt((dq / 2) ** 2 - beyond**2))
    if edge_length < flat["length"][0] - 1e-6:
        raise ValueError("flat_pass_y_mm: the flat's edges fall short of its length")
    if p["em_quarter_projection_mm"] < top - flat_z + CLEAR_MM:
        raise ValueError("em_quarter_projection_mm: the collet would not clear the jaw tops and the grip")
    flat_rpm, flat_feed = _speed(plan, "flat")

    # The keyseat: S mid-band on the seat's nominal, so the floor stands S
    # less the seat's diameter under the seat's top; the end radius centred
    # the end set from the shoulder; the walls to the key.
    key = f["keyseat"]
    floor = _mid(key["s"]) - 2 * seat_r
    _agree(plan, "keyseat_floor_z_mm", floor)
    if floor < pilot_top + 1e-6:
        raise ValueError("the keyseat's floor is under the pilot's top: the way in cuts it")
    end_x = shoulder_x + key["end_set_nominal"]
    entry_x = p["keyseat_entry_x_mm"]
    if not (seat_end_x + d1 / 2 + SAFE_MM <= entry_x <= pilot_end_x - d1 / 2):
        raise ValueError("keyseat_entry_x_mm: the 1.00 mm end mill does not come down over the pilot clear of the seat")
    count = math.ceil(-floor / (LEVEL_FRACTION * d1) - 1e-9)
    if count != p["keyseat_level_count"]:
        raise ValueError(f"process.keyseat_level_count {p['keyseat_level_count']}, the recipe computes {count}")
    step = -floor / count
    _agree(plan, "keyseat_level_mm", step)
    if _cut(plan, "keyseat", "axial_doc_mm") + 1e-6 < step:
        raise ValueError("'keyseat' axial_doc_mm is under one level's depth")
    levels = [_r(-step * (k + 1)) for k in range(count)]
    levels[-1] = _r(floor)
    wall_count = math.ceil(-floor / (WALL_LEVEL_FRACTION * d1) - 1e-9)
    if wall_count != p["walls_level_count"]:
        raise ValueError(f"process.walls_level_count {p['walls_level_count']}, the recipe computes {wall_count}")
    wall_step = -floor / wall_count
    _agree(plan, "walls_level_mm", wall_step)
    if _cut(plan, "walls", "axial_doc_mm") + 1e-6 < wall_step:
        raise ValueError("'walls' axial_doc_mm is under one level's depth")
    wall_levels = [_r(-wall_step * (k + 1)) for k in range(wall_count)]
    wall_levels[-1] = _r(floor)
    stated = (p["wall_width_min_in"], p["wall_width_max_in"], p["wall_width_step_in"])
    widths = (WALL_WIDTHS_IN[0], WALL_WIDTHS_IN[-1], WALL_WIDTHS_IN[1] - WALL_WIDTHS_IN[0])
    if not all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(stated, widths)):
        raise ValueError("process.wall_width_*_in are not the recipe's walls programs' widths")
    clearance = key["key_clearance"]
    step_in = WALL_WIDTHS_IN[1] - WALL_WIDTHS_IN[0]
    if step_in * IN > clearance[1] - clearance[0] + 1e-9:
        raise ValueError("the walls programs step wider than note 1's clearance band")
    rough_w = WALL_WIDTHS_IN[0] * IN - ROUGH_UNDER_MM
    _agree(plan, "rough_width_mm", rough_w)
    rough_o = (rough_w - d1) / 2
    if rough_o <= 0 or rough_o > d1 / 2:
        raise ValueError("the roughing contour leaves the slot's middle uncut")
    if p["em_one_projection_mm"] < top - floor + CLEAR_MM:
        raise ValueError("em_one_projection_mm: the collet would not clear the jaw tops and the grip")
    if end_x - max(WALL_WIDTHS_IN) * IN / 2 < shoulder_x + 1e-6:
        raise ValueError("the keyseat's end runs into the shoulder")
    rough_rpm, rough_feed = _speed(plan, "keyseat")
    walls_rpm, walls_feed = _speed(plan, "walls")
    if walls_rpm != rough_rpm:
        raise ValueError("the walls run at another speed than the roughing: the file has no stop")

    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")
    names = {t["id"]: t["name"] for t in plan["tools"]}

    # Keep-outs beside the jaws: what each cutter must not touch.
    grip_box = _box("grip beyond the flat", (grip_end_x, flat_far_x), (-grip_r, grip_r), grip_top)
    neck_box = _box("neck", (step_x, shoulder_x), (-neck_top - seat_r, neck_top + seat_r), neck_top)
    shoulder_box = _box("shoulder and neck", (grip_end_x, shoulder_x), (-grip_r, grip_r), grip_top)
    pilot_box = _box("pilot", (seat_end_x, pilot_end_x), (-pilot_top - seat_r, pilot_top + seat_r), pilot_top)

    frame = {
        "origin": [seat_r, 0.0, length],
        "axes": [[0.0, 0.0, 1.0], [0.0, -1.0, 0.0], [1.0, 0.0, 0.0]],
    }
    stock = ((-length, 0.0), (-grip_r, grip_r), (-seat_r - grip_r, grip_top))

    def job(tool: str, dia: float, flutes: int, rpm: float, feed: float, key: str, label: str, lines: list[str]) -> dict[str, Any]:
        return {
            "tool": tool,
            "dia": dia,
            "shape": "endmill",
            "flutes": flutes,
            "rpm": rpm,
            "feed": feed,
            "plunge": feed,
            "label": label,
            "ops": [[key, label, lines]],
        }

    jobs = [
        job("em-quarter", dq, int(_cut(plan, "flat", "flutes")), flat_rpm, flat_feed, "flat", "witness flat",
            _flat(flat_entry_x, flat_end_x, pass_y, flat_z, clear)),
        job("em-one", d1, int(_cut(plan, "keyseat", "flutes")), rough_rpm, rough_feed, "keyseat", "keyseat rough",
            _contour(entry_x, end_x, rough_o, levels, clear)),
    ]
    walls = {}
    for w in WALL_WIDTHS_IN:
        o = (w * IN - d1) / 2
        walls[w] = o
        jobs.append(
            job("em-one", d1, int(_cut(plan, "walls", "flutes")), walls_rpm, walls_feed, _walls_program(w),
                f"keyseat walls {w:.4f}", _contour(entry_x, end_x, o, wall_levels, clear))
        )

    tq, t1 = numbers["em-quarter"], numbers["em-one"]
    slot_window = ((shoulder_x, pilot_end_x), (-d1, d1))

    def slot_checks(name: str, o: float, loads: bool) -> list[list[Any]]:
        centre_points = [
            [_r(x), _r(y)]
            for x in (seat_end_x, (seat_end_x + end_x) / 2, end_x)
            for y in (-o, 0.0, o)
        ]
        return [
            [name, "tool_changes", {"z_top": grip_top, "tools": [t1] if loads else [], "loads_first": loads}],
            [name, "spindle", {"rpm": [[rough_rpm]]}],
            [name, "pauses", {"z_top": grip_top, "count": 0}],
            [name, "depth", {"z_min": _r(floor)}],
            [name, "rapids_clear", {"z_top": 0.0}],
            [name, "air_feed", {"z_top": 0.0}],
            [
                name,
                "bounds",
                {
                    "window": slot_window,
                    "x": (_r(end_x - o), _r(entry_x)),
                    "y": (-_r(o), _r(o)),
                    "z_min": _r(floor),
                    "arc": "G2",
                },
            ],
            [name, "cleared", {"points": centre_points, "radius": d1 / 2, "z": _r(floor)}],
            [name, "keep_out", {"radius": d1 / 2, "boxes": [*jaws, shoulder_box, pilot_box]}],
        ]

    flat_points = [
        [_r(x), _r(y)]
        for x in (flat_far_x + 0.01, (flat_far_x + step_x) / 2, step_x)
        for y in (-half_chord, 0.0, half_chord)
    ]
    expect: list[list[Any]] = [
        [PROGRAMS[0][0], "tool_changes", {"z_top": grip_top, "tools": [tq], "loads_first": True}],
        [PROGRAMS[0][0], "spindle", {"rpm": [[flat_rpm]]}],
        [PROGRAMS[0][0], "pauses", {"z_top": grip_top, "count": 0}],
        [PROGRAMS[0][0], "depth", {"z_min": _r(flat_z)}],
        # Over the neck the stock stands under the flat's plane: no rapid
        # ends below that plane.
        [PROGRAMS[0][0], "rapids_clear", {"z_top": _r(flat_z)}],
        [PROGRAMS[0][0], "air_feed", {"z_top": grip_top}],
        [PROGRAMS[0][0], "cleared", {"points": flat_points, "radius": dq / 2, "z": _r(flat_z)}],
        [PROGRAMS[0][0], "keep_out", {"radius": dq / 2, "boxes": [*jaws, grip_box, neck_box]}],
        *slot_checks(PROGRAMS[1][0], rough_o, True),
    ]
    for (name, _keys), w in zip(PROGRAMS[2:], WALL_WIDTHS_IN):
        expect += slot_checks(name, walls[w], False)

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
        "frames": {"arbor": frame},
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
    program; returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    frame = ctx["frames"]["arbor"]
    model = rt.import_step(doc, "Arbor", ctx["step"], frame["origin"], frame["axes"])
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
            flutes=section.get("flutes"),
        )
        for key, label, lines in section["ops"]:
            ops[key] = rt.custom(target, tc, label, lines)
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}


# The arbor's keyseat and flat are cut on a turned part; the as-machined
# report models a blank milled from a box, not a turned arbor's surfaces.
AS_MACHINED_NOT_COVERED = (
    "the keyseat and the witness flat are milled into a part the lathe turned;"
    " the as-machined report has no turned blank to start from"
)

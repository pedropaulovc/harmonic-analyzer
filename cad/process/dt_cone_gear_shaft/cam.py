"""FreeCAD CAM recipe for MHA-DT-04, the cone gear shaft: its keyseat along
land 1.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The shaft's stations,
land 1's and land 2's diameters and the keyseat's S band and end set come
from the feature export; the vise, the parallel, the collar's place outside
the jaws, the levels and the projection from ``plan.toml`` ``[parameters]``
and ``milling_cuts``; the end mill's diameter and flute length from
``shop/``. Every path is written here (``rt.custom``). Typed here, because no
record carries them: the safe and clearance heights and the vise jaws' depth
(keep-out shapes only).

Route (``plan.toml``): the shaft is finished on the lathe. On the mill it
lies along the vise jaws on one 1 in parallel on edge, land 1 gripped, the
journal to the left and the collar just outside the jaws' left side.
dt-cone-gear-shaft-01-keyseat cuts the keyseat at the end mill's own width
(the drawing's width is a REF: the 1/16 cutter's 0/+.002), one pass a level
from the air past land 1's end, over land 2, to the end radius's centre the
end set from the collar; each level starts from the air again. The floor
stands S mid-band under land 1's far side at its nominal diameter.

Work frame (G54): X0 the collar's tip-side face, +X toward the tip; Y0 the
shaft's axis; Z0 land 1's top.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "dt_cone_gear_shaft"
COMMENT = "MHA-DT-04 cone gear shaft"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cone-gear-shaft-01-keyseat", ("keyseat",)),
)
# The program loads its own tool (M6, the tool setter).
LOAD_FIRST_TOOL = ("dt-cone-gear-shaft-01-keyseat",)
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the lathe tools, the gauges and the file are not).
CAM_TOOLS = ("em-keyseat",)
IN = 25.4
# The descent starts this far above land 1's top: real G0 brings the cutter
# to it, in the air past land 1's end.
SAFE_MM = 1.0
# Moves to and from the cut run this far above the jaw tops.
CLEAR_MM = 5.0
# Keep-outs: each vise jaw's depth away from the land it holds.
JAW_DEPTH_MM = IN
# The most one level takes, as a share of the cutter's diameter: slotting at
# full width with a 1/16 HSS end mill, the author's limit (the chip load's
# source gives no depth).
LEVEL_FRACTION = 0.12
# The collet's nose stays this far over the jaw tops at the floor.
COLLET_OVER_JAWS_MM = 3.0
# The cutter's centre keeps to the axis within this (keep-out shapes either
# side of the keyseat, this far outside the cutter).
WALL_MM = 0.01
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
    """(rpm, mm/min) the plan authors on the cut, agreeing with the rpm its
    operation prints (the operation's feed is printed text)."""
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
    if plane["axis"] != "z":
        raise ValueError(f"{name}: expected a model Z plane")
    return plane["value"]


def _mid(band: list[float]) -> float:
    return (band[0] + band[1]) / 2


def _slot(entry_x: float, end_x: float, levels: list[float], clear: float) -> list[str]:
    """The keyseat on the axis at each level: down in the air at ``entry_x``
    (past land 1's end, over land 2), along -X to the end radius's centre
    ``end_x``; up and back to the air for the next level."""
    ex, cx = _r(entry_x), _r(end_x)
    lines = [f"G0 Z{_r(clear):.3f}", f"G0 X{ex:.3f} Y0.000", f"G0 Z{_r(SAFE_MM):.3f}"]
    for k, z in enumerate(levels):
        if k:
            lines += [f"G0 Z{_r(SAFE_MM):.3f}", f"G0 X{ex:.3f} Y0.000"]
        lines += [f"G1 Z{_r(z):.3f} F{{plunge}}", f"G1 X{cx:.3f} F{{feed}}"]
    lines.append(f"G0 Z{_r(clear):.3f}")
    return lines


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    f = features["features"]
    p = plan["parameters"]

    # The shaft along its axis (model Z from the front end) and the work
    # frame's X (from the collar's tip-side face).
    if not math.isclose(_plane(f, "front_end"), 0.0, abs_tol=1e-9):
        raise ValueError("front_end: expected the model's Z0")
    seat_z = _plane(f, "collar_seat")
    length = _plane(f, "tip_end")
    _agree(plan, "shaft_length_mm", length)
    land = f["land_1"]
    if land["axis"] != [0.0, 0.0, 1.0] or not math.isclose(land["at"][2], seat_z, abs_tol=1e-6):
        raise ValueError("land_1: expected along model +Z from the collar's tip-side face")
    land_r = land["dia_ref"] / 2
    land_end_x = land["length_nominal"]
    land2_r = f["land_2"]["dia_ref"] / 2
    collar_r = f["collar"]["dia_ref"] / 2
    tip_x = length - seat_z
    if not land2_r < land_r < collar_r:
        raise ValueError("the lands and the collar do not step down toward the tip")

    # The keyseat: on model +X (the frame's +Z), its end radius centred the
    # end set from the collar, its floor S mid-band under land 1's far side.
    key = f["keyseat"]
    if key["end_set_from"] != "collar_seat" or key["at"][1] != 0.0 or key["at"][0] <= 0.0:
        raise ValueError("keyseat: expected on model +X, its end set from collar_seat")
    start_x = key["end_set_nominal"]
    if not math.isclose(key["at"][2] - seat_z, start_x, abs_tol=1e-6):
        raise ValueError("keyseat: 'at' is not its end set from the collar's face")
    _agree(plan, "keyseat_start_x_mm", start_x)
    floor = _mid(key["s"]) - 2 * land_r
    _agree(plan, "keyseat_floor_z_mm", floor)
    land2_top = land2_r - land_r
    if floor < land2_top + 1e-6:
        raise ValueError("the keyseat's floor is under land 2's top: the way in cuts it")

    tool = _shop_tool(plan, shop, "em-keyseat")
    d = tool["diameter_mm"]
    for name in ("cutter_dia_mm", "radial_woc_mm"):
        if not math.isclose(_cut(plan, "keyseat", name), d, abs_tol=1e-6):
            raise ValueError(f"'keyseat' {name} is not the 1/16 end mill's diameter")
    _agree(plan, "em_dia_mm", d)
    if not math.isclose(d, key["width_ref"], abs_tol=1e-6):
        raise ValueError("the end mill is not the keyseat's width")
    if -floor > tool["flute_length_mm"]:
        raise ValueError("the keyseat is deeper than the end mill's flutes")
    if not key["end_set"][0] <= start_x <= key["end_set"][1]:
        raise ValueError("the keyseat's end is outside its end-set band")
    if start_x - d / 2 <= 0.0:
        raise ValueError("the keyseat's end runs into the collar")
    entry_x = land_end_x + d
    _agree(plan, "keyseat_end_x_mm", entry_x)
    if entry_x + d / 2 > tip_x:
        raise ValueError("the way in is past the tip: nothing under it is checked")
    _agree(plan, "keyseat_from_mm", seat_z + start_x - d / 2)
    _agree(plan, "keyseat_to_mm", seat_z + land_end_x)

    count = math.ceil(-floor / (LEVEL_FRACTION * d) - 1e-9)
    if count != p["keyseat_level_count"]:
        raise ValueError(
            f"process.keyseat_level_count {p['keyseat_level_count']}, the recipe computes {count}"
        )
    step = -floor / count
    _agree(plan, "keyseat_level_mm", step)
    if _cut(plan, "keyseat", "axial_doc_mm") + 1e-6 < step:
        raise ValueError("'keyseat' axial_doc_mm is under one level's depth")
    levels = [_r(-step * (k + 1)) for k in range(count)]
    levels[-1] = _r(floor)

    # The vise: land 1 on the parallel between the jaws, the collar's
    # tip-side face collar_gap_mm outside their left side.
    gap = p["collar_gap_mm"]
    if gap <= 0.0:
        raise ValueError("collar_gap_mm: the collar is not outside the jaws")
    _agree(plan, "front_overhang_mm", seat_z + gap)
    jaw_top = p["vise_jaw_height_mm"] - p["parallel_height_mm"] - 2 * land_r
    _agree(plan, "jaw_top_over_land_mm", jaw_top)
    if jaw_top <= 0.0:
        raise ValueError("land 1's top stands over the jaw tops: the plan says under")
    width = p["vise_jaw_width_mm"]
    jaw_x = (gap, gap + width)
    if jaw_x[1] < land_end_x:
        raise ValueError("land 1 runs out past the jaws' right side")
    jaws = [
        _box("fixed jaw", jaw_x, (land_r, land_r + JAW_DEPTH_MM), jaw_top),
        _box("moving jaw", jaw_x, (-land_r - JAW_DEPTH_MM, -land_r), jaw_top),
    ]
    # The collar: the cutter's end must stop short of its tip-side face.
    collar_box = _box(
        "collar", (-f["collar"]["length"][1], 0.0), (-collar_r, collar_r), collar_r - land_r
    )
    # The keyseat's width is the cutter's: land 1 either side of it, from
    # WALL_MM outside the cutter on the axis, is not to be cut.
    walls = [
        _box("land 1 beside the keyseat (+Y)", (0.0, land_end_x), (d / 2 + WALL_MM, land_r), 0.0),
        _box("land 1 beside the keyseat (-Y)", (0.0, land_end_x), (-land_r, -d / 2 - WALL_MM), 0.0),
    ]
    # The cutter's shank between the jaw faces, the collet over the jaw tops.
    if d >= 2 * land_r:
        raise ValueError("the cutter is as wide as the land between the jaws")
    if p["em_projection_mm"] < jaw_top - floor + COLLET_OVER_JAWS_MM:
        raise ValueError("em_projection_mm: the collet would not clear the jaw tops")
    _agree(plan, "land_1_half_mm", land_r)
    clear = jaw_top + CLEAR_MM

    rpm, feed = _speed(plan, "keyseat")
    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")
    names = {t["id"]: t["name"] for t in plan["tools"]}

    # Frame (model point -> axes · (p - origin)): X along the shaft toward
    # the tip (model +Z), Z up the keyseat's side (model +X), Y = Z × X
    # (model -Y); origin land 1's top at the collar's tip-side face.
    frame = {
        "origin": [land_r, 0.0, seat_z],
        "axes": [[0.0, 0.0, 1.0], [0.0, -1.0, 0.0], [1.0, 0.0, 0.0]],
    }
    stock = ((-seat_z, tip_x), (-collar_r, collar_r), (-land_r - collar_r, collar_r - land_r))

    jobs = [
        {
            "tool": "em-keyseat",
            "dia": d,
            "shape": "endmill",
            "flutes": int(_cut(plan, "keyseat", "flutes")),
            "rpm": rpm,
            "feed": feed,
            "plunge": feed,
            "label": "keyseat",
            "ops": [["keyseat", "keyseat", _slot(entry_x, start_x, levels, clear)]],
        }
    ]

    name = PROGRAMS[0][0]
    points = [[_r(x), 0.0] for x in (start_x, (start_x + land_end_x) / 2, land_end_x)]
    expect: list[list[Any]] = [
        [name, "tool_changes", {"z_top": jaw_top, "tools": [numbers["em-keyseat"]], "loads_first": True}],
        [name, "spindle", {"rpm": [[rpm]]}],
        [name, "pauses", {"z_top": jaw_top, "count": 0}],
        [name, "depth", {"z_min": _r(floor)}],
        [name, "rapids_clear", {"z_top": 0.0}],
        [name, "air_feed", {"z_top": 0.0}],
        [name, "cleared", {"points": points, "radius": d / 2, "z": _r(floor)}],
        [name, "keep_out", {"radius": d / 2, "boxes": [*jaws, collar_box, *walls]}],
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
        "frames": {"shaft": frame},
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
    frame = ctx["frames"]["shaft"]
    model = rt.import_step(doc, "Shaft", ctx["step"], frame["origin"], frame["axes"])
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


# The keyseat is cut on a turned part; the as-machined report models a blank
# milled from a box, not a turned shaft's surfaces.
AS_MACHINED_NOT_COVERED = (
    "the keyseat is milled into a shaft the lathe turned;"
    " the as-machined report has no turned blank to start from"
)

"""FreeCAD CAM recipe for MHA-DT-37-TL-01, the form-cutter bit: its flat and
the scribed outline of its form.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The rod's diameter,
the face's height over the axis, the flat's length from P1 and the form's
outline come from the feature export; the overhang, P1's stock, the levels,
the scribe's depth and offset, the V-block and the speeds from ``plan.toml``
``[parameters]`` and ``milling_cuts``; the end mill's and the engraving bit's
diameters from ``shop/``. Every path is written here (``rt.custom``). Typed
here, because neither record carries them: the safe and clearance heights,
the run into air past the rod's side and the vise jaws' depth (keep-out
shapes only).

Route (``plan.toml``): the blank lies in a V-block stood in the vise, its tip
end .30 in out past the block's left face. dt-cone-tip-gear-tl-form-cutter-
01-flat-form sweeps the 1/8 in end mill across the rod along Y at two levels
down to the face (the flat, its end wall straight), then the engraving bit
scribes the form's outline on the face, just outside the form, from the
rod's one side round the tip to its other side, entering and leaving in air.

Work frame (G54): X0 the blank's sawn (tip) end, +X along the blank toward
the V-block; Y0 the blank's axis, +Y model +Z; Z0 the blank's top (the face
is model +Y up).
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "dt_cone_tip_gear_tl_form_cutter"
COMMENT = "MHA-DT-37-TL-01 form-cutter bit"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cone-tip-gear-tl-form-cutter-01-flat-form", (("flat",), ("scribe",))),
)
# The program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = ("dt-cone-tip-gear-tl-form-cutter-01-flat-form",)
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the files are not).
CAM_TOOLS = ("endmill", "engraver")
# Moves into a cut start this far above the surface they enter.
SAFE_MM = 1.0
# Moves to and from the work run this far above the V-block's and the jaws'
# tops; each tool projects at least those plus its depth plus this.
CLEAR_MM = 5.0
# Each sweep and the scribe start and end this far into air past the rod's side.
AIR_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the V-block's side; the jaws
# reach this far past either end of the block.
JAW_DEPTH_MM = 25.4
JAW_REACH_MM = 60.0
# The least shank length a collet grips.
GRIP_MIN_MM = 9.5
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# The scribed line's inner edge may stand this much inside the form where
# the offset turns a concave corner (its chords cut it): .0002 in, under the
# loupe's .1 mm reticle step, and the form is filed to the line's edge.
SCRIBE_TOL_MM = 0.005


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
    """The rod, the face and the form from the export, in the model frame:
    the bit's axis along model +X with P1 at the origin and the shank end at
    −BitLength; the face the plane model Y = its height over the axis; the
    form's outline as [x, z] points on it, from one shoulder at the rod's
    edge round the tip to the other."""
    f = features["features"]
    rod, flat = f["rod"], f["flat"]
    if rod["axis"] != [1.0, 0.0, 0.0] or rod["at"][1:] != [0.0, 0.0]:
        raise ValueError("rod: expected the model +X axis through the origin")
    if not math.isclose(rod["at"][0], -rod["length_nominal"], abs_tol=1e-6):
        raise ValueError("rod: 'at' is not the shank end")
    plane = flat["plane"]
    if plane["frame"] != "model" or plane["axis"] != "y":
        raise ValueError("flat: expected a model Y plane")
    outline = [[float(x), float(z)] for x, z in flat["outline"]]
    radius = rod["dia_ref"] / 2
    if not (
        math.isclose(outline[0][1], radius, abs_tol=1e-6)
        and math.isclose(outline[-1][1], -radius, abs_tol=1e-6)
    ):
        raise ValueError("flat: the form's outline does not run from the rod's +Z edge to its -Z edge")
    if not min(x for x, _z in outline) >= flat["shoulder_x"] - 1e-6:
        raise ValueError("flat: the form's outline reaches behind its shoulders")
    return {
        "dia": rod["dia_ref"],
        "face_height": plane["value"],
        "flat_length": flat["length_nominal"],
        "outline": outline,
        "shoulder_x": flat["shoulder_x"],
        "flank_end_z": flat["flank_end_z"],
    }


def _right_normals(points: list[list[float]]) -> list[list[float]]:
    """Unit right-hand normal of each segment of an open polyline."""
    normals = []
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        length = math.hypot(x1 - x0, y1 - y0)
        normals.append([(y1 - y0) / length, -(x1 - x0) / length])
    return normals


def _offset(points: list[list[float]], distance: float) -> list[list[float]]:
    """``points`` moved ``distance`` to the right of their direction of travel,
    each inner vertex along its two segments' mitred normal."""
    normals = _right_normals(points)
    out = []
    for i, (x, y) in enumerate(points):
        a = normals[max(i - 1, 0)]
        b = normals[min(i, len(normals) - 1)]
        nx, ny = a[0] + b[0], a[1] + b[1]
        scale = math.hypot(nx, ny)
        nx, ny = nx / scale, ny / scale
        miter = distance / max(nx * a[0] + ny * a[1], 0.5)
        out.append([x + nx * miter, y + ny * miter])
    return out


def _segment_distance(p: list[float], a: list[float], b: list[float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    t = min(max(t, 0.0), 1.0)
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _polyline_distance(p: list[float], line: list[list[float]]) -> float:
    return min(_segment_distance(p, a, b) for a, b in zip(line, line[1:]))


def _signed_area(points: list[list[float]]) -> float:
    return 0.5 * sum(
        x0 * y1 - x1 * y0
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1])
    )


def _sweeps(x: float, levels: list[float], y_end: float, clear: float) -> list[str]:
    """One sweep across the rod along Y at each level, alternating direction,
    each entering and leaving in air past the rod's side."""
    clear, safe = _r(clear), _r(SAFE_MM)
    lines = [f"G0 Z{clear:.3f}"]
    side = -1.0
    for z in levels:
        lines += [
            f"G0 X{_r(x):.3f} Y{_r(side * y_end):.3f}",
            f"G0 Z{safe:.3f}",
            f"G1 Z{_r(z):.3f} F{{feed}}",
            f"G1 Y{_r(-side * y_end):.3f} F{{feed}}",
            f"G0 Z{safe:.3f}",
        ]
        side = -side
    return lines + [f"G0 Z{clear:.3f}"]


def _scribe(path: list[list[float]], z_face: float, z: float, clear: float) -> list[str]:
    """Down beside the rod in air to just above the face, in to depth, along
    the path, out at its far end in air."""
    clear = _r(clear)
    (x0, y0) = path[0]
    lines = [
        f"G0 Z{clear:.3f}",
        f"G0 X{_r(x0):.3f} Y{_r(y0):.3f}",
        f"G0 Z{_r(z_face + SAFE_MM):.3f}",
        f"G1 Z{_r(z):.3f} F{{plunge}}",
    ]
    lines += [f"G1 X{_r(x):.3f} Y{_r(y):.3f} F{{feed}}" for x, y in path[1:]]
    return lines + [f"G0 Z{clear:.3f}"]


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]
    dia = g["dia"]
    radius = dia / 2
    if not math.isclose(p["rod_dia_mm"], dia, abs_tol=1e-6):
        raise ValueError("process.rod_dia_mm is not the export's rod")

    em = _shop_tool(plan, shop, "endmill")["diameter_mm"]
    _agree(plan, "endmill_dia_mm", em)
    if not math.isclose(_cut(plan, "flat", "cutter_dia_mm"), em, abs_tol=1e-6):
        raise ValueError("'flat' cutter_dia_mm is not the end mill's")
    r_em = em / 2
    engraver_shank = _shop_tool(plan, shop, "engraver")["diameter_mm"]

    # Frame (model point -> axes · (p - origin)): X back along the bit from
    # the sawn end (model −X), Z up the face's normal (model +Y), origin the
    # rod's top over its axis in the sawn end's plane, P1's stock ahead of P1.
    stock_x = p["tip_stock_mm"]
    frame = _frame([stock_x, radius, 0.0], [0.0, 0.0, 1.0], [0.0, 1.0, 0.0])
    p1 = _to(frame, [0.0, 0.0, 0.0])
    if not (
        math.isclose(p1[0], stock_x, abs_tol=1e-9)
        and math.isclose(p1[1], 0.0, abs_tol=1e-9)
        and math.isclose(p1[2], -radius, abs_tol=1e-9)
    ):
        raise ValueError("the frame does not put P1 on the axis, its stock from the sawn end")

    face_z = _to(frame, [0.0, g["face_height"], 0.0])[2]
    _agree(plan, "face_z_mm", face_z)
    flat_end = stock_x + g["flat_length"]
    _agree(plan, "flat_end_in", flat_end / 25.4)
    _agree(plan, "flat_woc_mm", flat_end)
    sweep_x = flat_end - r_em
    _agree(plan, "flat_end_x_mm", sweep_x)
    if sweep_x - r_em > 0.0:
        raise ValueError("the end mill's sweep leaves the sawn end uncut")
    y_end = radius + r_em + AIR_MM
    _agree(plan, "flat_y_mm", y_end)
    levels_n = int(p["flat_levels"])
    _agree(plan, "flat_doc_mm", -face_z / levels_n)
    levels = [face_z * (k + 1) / levels_n for k in range(levels_n)]
    _agree(plan, "shoulder_in", -g["shoulder_x"] / 25.4)
    _agree(plan, "shoulder_width_in", 2 * g["flank_end_z"] / 25.4)

    # The scribe: the outline on the face in the setup's XY, moved out of the
    # form (away from the tongue and the rod behind its shoulders) by half the
    # line's width, run on from the rod's side in air at each end.
    form = [_to(frame, [x, g["face_height"], z])[:2] for x, z in g["outline"]]
    if min(x for x, _y in form) <= 0.0:
        raise ValueError("the form reaches past the blank's sawn end: raise process.tip_stock_mm")
    body = form + [[form[-1][0] + 10.0, form[-1][1]], [form[0][0] + 10.0, form[0][1]]]
    if _signed_area(body) <= 0:
        raise ValueError("the outline does not run anticlockwise round the form: its offset side is wrong")
    offset = p["scribe_offset_mm"]
    depth = p["scribe_depth_mm"]
    half_line = 0.05 + depth * math.tan(math.radians(15.0))
    _agree(plan, "scribe_offset_mm", half_line)
    path = _offset(form, offset)
    path = (
        [[path[0][0], radius + AIR_MM]]
        + path
        + [[path[-1][0], -radius - AIR_MM]]
    )
    nearest = min(_polyline_distance(q, form) for q in path[1:-1])
    if nearest < offset - SCRIBE_TOL_MM:
        raise ValueError(f"the scribe's path comes {nearest:.4f} mm from the form, under its offset")
    scribe_z = face_z - depth
    if not math.isclose(_cut(plan, "scribe", "axial_doc_mm"), depth, abs_tol=1e-9):
        raise ValueError("'scribe' axial_doc_mm is not process.scribe_depth_mm")

    speeds = {name: _speed(plan, name) for name in ("flat", "scribe")}
    if speeds["flat"] != (p["endmill_rpm"], p["endmill_feed_per_min_mm"]):
        raise ValueError("'flat': not process.endmill_rpm and its feed")
    if speeds["scribe"] != (p["scribe_rpm"], p["scribe_feed_per_min_mm"]):
        raise ValueError("'scribe': not process.scribe_rpm and its feed")
    names = {tool["id"]: tool["name"] for tool in plan["tools"]}
    numbers = {
        tool["id"]: n
        for n, tool in enumerate((x for x in plan["tools"] if x["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # The V-block from its left face, the jaws beside it (their tops at most
    # the block's), the clamp at the block's right end; every tool works in
    # the overhang and its collet passes over the block's top at the deepest cut.
    overhang = p["tip_overhang_mm"]
    block_x = (overhang, overhang + p["v_block_length_mm"])
    half = p["v_block_half_width_mm"]
    top = p["v_block_top_over_rod_mm"]
    if flat_end >= overhang or p["probe_x_mm"] + radius >= overhang:
        raise ValueError("the flat or the probe's touch reaches the V-block")
    if p["probe_x_mm"] - radius <= flat_end:
        raise ValueError("the probe's Z0 touch lands on the flat")
    if p["tool_projection_min_mm"] < top - scribe_z + CLEAR_MM:
        raise ValueError("tool_projection_min_mm: the collet would reach the V-block's top")
    if p["tool_projection_min_mm"] > p["endmill_oal_mm"] - GRIP_MIN_MM:
        raise ValueError("tool_projection_min_mm: leaves the end mill too little to grip")
    boxes = [
        _box("V-block", block_x, (-half, half), top),
        _box(
            "clamp",
            (overhang + p["clamp_from_face_mm"], block_x[1]),
            (-half, half),
            p["clamp_top_over_rod_mm"],
        ),
        _box(
            "moving jaw",
            (block_x[0] - JAW_REACH_MM, block_x[1] + JAW_REACH_MM),
            (-half - JAW_DEPTH_MM, -half),
            top,
        ),
        _box(
            "fixed jaw",
            (block_x[0] - JAW_REACH_MM, block_x[1] + JAW_REACH_MM),
            (half, half + JAW_DEPTH_MM),
            top,
        ),
    ]
    clear = top + CLEAR_MM
    stock = ((0.0, 76.2), (-radius, radius), (-dia, 0.0))

    jobs = [
        {
            "tool": "endmill",
            "dia": em,
            "shape": "endmill",
            "flutes": 3,
            "rpm": speeds["flat"][0],
            "feed": speeds["flat"][1],
            "plunge": speeds["flat"][1],
            "label": "flat",
            "ops": [["flat", "mill the flat to the face", _sweeps(sweep_x, levels, y_end, clear)]],
        },
        {
            "tool": "engraver",
            "dia": engraver_shank,
            "shape": "endmill",
            "flutes": 1,
            "rpm": speeds["scribe"][0],
            "feed": speeds["scribe"][1],
            "plunge": p["scribe_plunge_per_min_mm"],
            "label": "scribe",
            "ops": [["scribe", "scribe the form's outline", _scribe(path, face_z, scribe_z, clear)]],
        },
    ]

    name = PROGRAMS[0][0]
    tn = numbers
    # Points the flat must clear (the sawn end to the flat's end, across the
    # rod) and the form's points the scribed line must pass over.
    flat_points = [
        [_r(x), _r(y)]
        for x in (0.0, flat_end / 2, flat_end - 0.05)
        for y in (-radius, 0.0, radius)
    ]
    form_points = [[_r(x), _r(y)] for x, y in form[:: max(len(form) // 24, 1)]]
    expect: list[list[Any]] = [
        [
            name,
            "tool_changes",
            {"z_top": top, "tools": [tn["endmill"], tn["engraver"]], "loads_first": True},
        ],
        [name, "spindle", {"rpm": [[speeds["flat"][0]], [speeds["scribe"][0]]]}],
        [name, "pauses", {"z_top": top, "count": 0}],
        [name, "depth", {"z_min": _r(scribe_z)}],
        [f"{name}@0", "rapids_clear", {"z_top": 0.0}],
        [f"{name}@0", "air_feed", {"z_top": 0.0}],
        [f"{name}@0", "cleared", {"points": flat_points, "radius": r_em, "z": _r(face_z)}],
        [f"{name}@0", "keep_out", {"radius": r_em, "boxes": boxes}],
        [f"{name}@1", "rapids_clear", {"z_top": _r(face_z)}],
        [f"{name}@1", "air_feed", {"z_top": _r(face_z)}],
        [
            f"{name}@1",
            "cleared",
            {"points": form_points, "radius": offset + 0.002, "z": _r(scribe_z)},
        ],
        [f"{name}@1", "keep_out", {"radius": engraver_shank / 2, "boxes": boxes}],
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
        "frames": {"bit": frame},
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
    frame = ctx["frames"]["bit"]
    model = rt.import_step(doc, "Bit", ctx["step"], frame["origin"], frame["axes"])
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

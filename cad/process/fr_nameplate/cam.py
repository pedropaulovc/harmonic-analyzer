"""FreeCAD CAM recipe for MHA-FR-04, the nameplate (one off).

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. No part dimension is
typed here: the outline (the drawing's traced DXF loop, exported as the
``outline`` feature's ``polyline``), the holes and the sheet's thickness
come from the manifest; the strip, the plate's place on it, the tape stack,
the cutter's tip height, the depth levels, the vise and the spoil plate
from ``plan.toml`` ``[parameters]``; the cutter's diameter, flute length,
speed and feed from the shop (``shop/``). Typed here, because neither
record carries them: the safe and clearance heights, the approach off the
spoil plate's end, the vise jaws' depth (keep-out shapes only), the share
of a printed band the posted path may use and the hole's entry.

Route (plan text in ``plan.toml``): a 2.20 in strip sawn off the .063 sheet
is bonded to the spoil plate on blue painter's tape on both faces with CA
glue between (``fixtures.sheet-spoil-plate``, gripped in the vise on
parallels), its factory long edge toward the fixed jaw, its left end flush
with the plate's left end. One file, fr-nameplate-01-sheet, with the 1/16 in
carbide downcut end mill: the four Ø.120 holes, each plunged near its centre
and opened by one circle; then the outline, cut round once. Every cut runs
three equal depth levels from the thickest sheet on the thickest tape
stack, the last with its tip a few thousandths into the spoil plate, so the
nameplate comes free of the strip on its own island of tape.

Work frame (G54): X0 the spoil plate's left end, Y0 the fixed jaw's face
(the spoil plate's back edge), +Y toward the fixed jaw; Z0 the spoil plate's
top. The nameplate lies with its width along X, its top edge toward the
fixed jaw. The cutter centre runs a cutter radius outside the outline,
anticlockwise round it, and clockwise round each hole (the part on its
left): conventional with a clockwise spindle. The traced outline is a
convex polygon of short chords; the cutter rounds each of its corners by a
small arc about the corner, so the path never leaves the offset.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "fr_nameplate"
COMMENT = "MHA-FR-04 nameplate"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (("fr-nameplate-01-sheet", ("sheet",)),)
# The file loads its own end mill (M6, the tool setter): the setup starts on
# whatever the mill last held.
LOAD_FIRST_TOOL = ("fr-nameplate-01-sheet",)
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task on a vise setup whose parallels break it.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these.
CAM_TOOLS = ("em-sixteenth",)
IN = 25.4
# The outline is entered from the air beyond the spoil plate's left end: the
# cutter comes down this far (beyond its radius) left of X0, then feeds in
# through the strip's left margin; it never plunges into the plate's sheet.
APPROACH_MM = 1.0
# The descent starts this far above the stock top: real G0 brings the cutter
# to it.
SAFE_MM = 1.0
# Moves to and from the cut run this far above the stock top.
CLEAR_MM = 5.0
# Keep-outs: each vise jaw's depth away from the spoil plate it grips.
JAW_DEPTH_MM = IN
# The posted path's cutter centre may stray from its offset by this share of
# the tightest printed band locating that edge; the rest is the machine's.
BAND_FRACTION = 0.1
# The finish circle is posted as this many equal clockwise arcs: each 30°.
HOLE_ARCS = 12
# A hole is plunged at this share of its finish cutter-centre radius off the
# hole's centre, then opened by the single finish circle.
HOLE_ENTRY_FRACTION = 0.5
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# Two traced vertices closer than this are one point (the loop's closing
# vertex repeats its first).
VERTEX_TOL_MM = 1e-6
# The rapid rate the cycle estimate takes (``_gcode.RAPID_MM_MIN``).
RAPID_MM_MIN = 2540.0


def _plan_operations(plan: dict[str, Any]):
    for setup in plan["setups"]:
        yield from setup.get("operations", ())


def _op_with_cut(plan: dict[str, Any], name: str) -> tuple[dict[str, Any], dict[str, Any]]:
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


def _setting(plan: dict[str, Any], shop: dict[str, Any], cut: str) -> tuple[float, float, int]:
    """(rpm, mm/min, flutes) of the shop setting the operation holding ``cut``
    names: its chip load × flutes × rpm."""
    op, _record_cut = _op_with_cut(plan, cut)
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    flutes = int(record["flutes"])
    return rpm, record["chip_load_mm_per_tooth"] * flutes * rpm, flutes


def _plan_tool(plan: dict[str, Any], tool: str) -> dict[str, Any]:
    return next(t for t in plan["tools"] if t["id"] == tool)


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _box(name: str, x: tuple[float, float], y: tuple[float, float], z_top: float) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _cross(a: tuple[float, float], b: tuple[float, float]) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _outline(feature: dict[str, Any]) -> tuple[list[tuple[float, float]], float, float]:
    """The traced loop's distinct vertices, anticlockwise, starting at the
    upper end of its left edge (the longest edge on X = 0), with the plate's
    width and height. The loop must be convex and span the printed sizes."""
    pts: list[tuple[float, float]] = []
    for x, y in feature["polyline"]:
        p = (float(x), float(y))
        if not pts or math.dist(p, pts[-1]) > VERTEX_TOL_MM:
            pts.append(p)
    if math.dist(pts[0], pts[-1]) <= VERTEX_TOL_MM:
        pts.pop()
    count = len(pts)
    area = 0.5 * sum(_cross(pts[k], pts[(k + 1) % count]) for k in range(count))
    if area < 0:
        pts.reverse()
    for k in range(count):
        a, b, c = pts[k - 1], pts[k], pts[(k + 1) % count]
        if _cross((b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])) < -1e-9:
            raise ValueError(f"outline: a concave corner at {b}")
    width = max(p[0] for p in pts)
    height = max(p[1] for p in pts)
    if min(p[0] for p in pts) != 0.0 or min(p[1] for p in pts) != 0.0:
        raise ValueError("outline: the loop does not start at the plate's lower-left")
    for key, size in (("width", width), ("height", height)):
        if not math.isclose(size, feature[f"{key}_nominal"], abs_tol=1e-6):
            raise ValueError(f"outline: the loop's {key} {size:.4f} is not the printed one")
    # Anticlockwise, the left edge runs downward: its start is its upper end.
    lefts = [
        k
        for k in range(count)
        if pts[k][0] == 0.0 and pts[(k + 1) % count][0] == 0.0
    ]
    start = max(lefts, key=lambda k: math.dist(pts[k], pts[(k + 1) % count]))
    return pts[start:] + pts[:start], width, height


def _offset_polygon(pts: list[tuple[float, float]], r: float) -> list[tuple]:
    """The cutter-centre path ``r`` outside a convex polygon run
    anticlockwise, from the middle of its first edge round to it again: each
    edge moved ``r`` to its right, each corner rounded by a G3 arc about it.
    Segments ("line", start, end) or ("arc", start, end, centre, clockwise)."""
    count = len(pts)
    edges = []
    for k in range(count):
        a, b = pts[k], pts[(k + 1) % count]
        d = math.dist(a, b)
        n = ((b[1] - a[1]) / d * r, -(b[0] - a[0]) / d * r)
        edges.append(((a[0] + n[0], a[1] + n[1]), (b[0] + n[0], b[1] + n[1])))
    pieces: list[tuple] = []
    for k in range(count):
        s, e = edges[k]
        pieces.append(("line", s, e))
        nxt = edges[(k + 1) % count][0]
        if math.dist(e, nxt) > 1e-9:
            pieces.append(("arc", e, nxt, pts[(k + 1) % count], False))
    first = pieces[0]
    mid = ((first[1][0] + first[2][0]) / 2, (first[1][1] + first[2][1]) / 2)
    return [("line", mid, first[2]), *pieces[1:], ("line", first[1], mid)]


def _moves(segs: list[tuple], shift: tuple[float, float]) -> tuple[list[str], float]:
    """The segments as feed moves in the work frame (each from the last end,
    as posted), and their length."""
    lines = []
    length = 0.0
    at = (_r(segs[0][1][0] + shift[0]), _r(segs[0][1][1] + shift[1]))
    for seg in segs:
        end = (_r(seg[2][0] + shift[0]), _r(seg[2][1] + shift[1]))
        if end == at:
            continue
        if seg[0] == "line":
            lines.append(f"G1 X{end[0]:.3f} Y{end[1]:.3f} F{{feed}}")
        else:
            c = (seg[3][0] + shift[0], seg[3][1] + shift[1])
            i, j = _r(c[0] - at[0]), _r(c[1] - at[1])
            lines.append(f"G3 X{end[0]:.3f} Y{end[1]:.3f} I{i:.3f} J{j:.3f} F{{feed}}")
        length += math.dist(at, end)
        at = end
    return lines, length


def _hole(name: str, c: tuple[float, float], radius: float, tol: float) -> list[dict[str, Any]]:
    """A hole's wall run clockwise (the part on the left), in four quarters
    from its +X point."""
    x, y = c
    pts = [(x + radius, y), (x, y - radius), (x - radius, y), (x, y + radius)]
    return [
        {
            "name": f"{name}, quarter {k + 1}",
            "start": list(pts[k]),
            "end": list(pts[(k + 1) % 4]),
            "centre": [x, y],
            "tol": tol,
        }
        for k in range(4)
    ]


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    f = features["features"]
    p = plan["parameters"]
    outline, width, height = _outline(f["outline"])
    sheet_t = f["back"]["thickness_nominal"]
    holes = [f[f"hole_{k}"] for k in range(1, 5)]

    tool = _plan_tool(plan, "em-sixteenth")
    em = shop["tools"][tool["ref"]]
    dia = em["diameter_mm"]
    r = dia / 2
    rpm, feed, flutes = _setting(plan, shop, "sheet")
    _agree(plan, "sheet_cutter_dia_mm", dia)
    if not math.isclose(_cut(plan, "sheet", "cutter_dia_mm"), dia, abs_tol=1e-6):
        raise ValueError("'sheet' cutter_dia_mm is not the end mill's diameter")
    # The downcut's helix pushes the bonded sheet onto the tape.
    if tool.get("axial_direction") != "down":
        raise ValueError("em-sixteenth: the plan's end mill must be a downcut")

    # Depth: equal levels down to the tip, from the thickest sheet on the
    # thickest tape stack, the tip into the spoil plate. Z0 is the plate
    # top, so the tip's depth into the plate is the same on every stack.
    stack = p["tape_stack_mm"]
    stack_lo, stack_hi = p["tape_stack_min_mm"], p["tape_stack_max_mm"]
    if not stack_lo <= stack <= stack_hi:
        raise ValueError("tape_stack_mm is outside its band")
    tip = p["sheet_tip_z_mm"]
    _agree(plan, "sheet_tip_into_plate_mm", -tip)
    if not -p["spoil_cut_max_mm"] <= tip <= 0.0:
        raise ValueError(
            "the cutter's tip must stand at or below the plate top, no deeper"
            " than spoil_cut_max_mm"
        )
    if stack_lo - tip < p["through_margin_min_mm"]:
        raise ValueError(
            "the tip is not through_margin_min_mm below the thinnest sheet's"
            " underside on the thinnest tape stack"
        )
    t_min, t_max = p["sheet_thickness_min_mm"], p["sheet_thickness_max_mm"]
    lo, hi = f["back"]["thickness"]
    if not (lo <= t_min <= sheet_t <= t_max <= hi):
        raise ValueError("the sheet's band is not inside the drawing's thickness")
    top = stack_hi + t_max
    depth = top - tip
    _agree(plan, "sheet_depth_mm", depth)
    if depth > em["flute_length_mm"]:
        raise ValueError(
            f"the cut ({depth:.3f}) is deeper than the end mill's flutes"
            f" ({em['flute_length_mm']:.3f})"
        )
    count = math.ceil(depth / (p["level_depth_max_fraction"] * dia) - 1e-9)
    if count != p["level_count"]:
        raise ValueError(f"process.level_count {p['level_count']}, the recipe computes {count}")
    step = depth / count
    _agree(plan, "level_depth_mm", step)
    if _cut(plan, "sheet", "axial_doc_mm") + 1e-6 < step:
        raise ValueError("'sheet' axial_doc_mm is under one level's depth")
    levels = [_r(top - step * (k + 1)) for k in range(count)]
    levels[-1] = _r(tip)

    # Holes: the cutter's radius exceeds half the hole's finish circle, so
    # one finish circle at the drilled band's middle clears the whole hole.
    # Plunge inside the finish circle and enter tangentially at the bottom on
    # a clockwise arc round a circle that holds the hole's centre.
    band = holes[0]["dia"]
    if any(h["dia"] != band for h in holes):
        raise ValueError("the four holes do not share one diameter band")
    hole_r = sum(band) / 4
    _agree(plan, "hole_dia_target_mm", 2 * hole_r)
    hole_tol = BAND_FRACTION * (band[1] - band[0]) / 2
    ring = hole_r - r
    if ring <= 0:
        raise ValueError("the cutter does not fit inside the hole")
    if ring > r - 1e-6:
        raise ValueError("the hole's finish circle leaves a core uncut")
    entry_r = HOLE_ENTRY_FRACTION * ring
    lead_j = (entry_r**2 - ring**2) / (2 * ring)

    # Layout. The strip's back edge on the fixed jaw (Y0), its left end at
    # X0; the plate's left edge part_left_x_mm in, its top edge
    # part_margin_y_mm from Y0.
    blank_l, blank_w = p["blank_x_in"] * IN, p["blank_y_in"] * IN
    _agree(plan, "blank_length_mm", blank_l)
    _agree(plan, "blank_width_mm", blank_w)
    left, margin = p["part_left_x_mm"], p["part_margin_y_mm"]
    shift = (left, -margin - height)
    entry_x = -r - APPROACH_MM
    if left - r - r < 0:
        raise ValueError("part_left_x_mm: the cutter's path runs off the strip's end")
    front = blank_w - margin - height
    right = blank_l - left - width
    _agree(plan, "blank_front_margin_mm", front)
    _agree(plan, "blank_right_margin_mm", right)
    if min(front, margin) < dia + p["saw_error_mm"] or right < dia:
        raise ValueError("the outline's path may run off the strip")
    if p["blank_width_min_in"] * IN > blank_w - p["saw_error_mm"] + 0.1 or (
        p["blank_width_max_in"] * IN < blank_w + p["saw_error_mm"] - 0.1
    ):
        raise ValueError("blank_width_min_in/_max_in are not the strip ± the saw error")

    # The spoil plate and the vise: the plate across the jaws, its back edge
    # on the fixed jaw (Y0), its top (Z0) below the jaw tops by the jaw
    # height less the parallels and the plate.
    plate_l, plate_w = p["plate_length_mm"], p["plate_width_mm"]
    if blank_l > plate_l or blank_w > plate_w:
        raise ValueError("the strip runs off the spoil plate")
    jaw_top = p["vise_jaw_height_mm"] - p["parallel_height_mm"] - p["plate_thickness_mm"]
    _agree(plan, "jaw_top_over_plate_mm", jaw_top)
    if p["em_projection_min_mm"] < jaw_top - tip + CLEAR_MM:
        raise ValueError(
            "em_projection_min_mm: the collet would not clear the jaw tops"
            " with the tip at the cut"
        )
    _agree(plan, "collet_over_jaw_mm", p["em_projection_min_mm"] + tip - jaw_top)
    clear = max(CLEAR_MM, jaw_top - top + CLEAR_MM)
    boxes = [
        _box("fixed jaw", (0.0, plate_l), (0.0, JAW_DEPTH_MM), jaw_top),
        _box("moving jaw", (0.0, plate_l), (-plate_w - JAW_DEPTH_MM, -plate_w), jaw_top),
        _box("spoil plate", (0.0, plate_l), (-plate_w, 0.0), -p["spoil_cut_max_mm"]),
    ]

    # Bond: each piece the cut leaves on the tape.
    polygon = 0.5 * sum(
        _cross(outline[k], outline[(k + 1) % len(outline)]) for k in range(len(outline))
    )
    plate_area = polygon - 4 * math.pi * hole_r**2
    _agree(plan, "plate_bond_area_mm2", plate_area)
    _agree(plan, "waste_bond_area_mm2", blank_l * blank_w - polygon)
    _agree(plan, "blank_area_mm2", blank_l * blank_w)
    _agree(plan, "entry_overhang_mm", r - entry_x)
    _agree(plan, "sheet_from_x_mm", left - r)
    _agree(plan, "sheet_to_x_mm", left + width + r)
    _agree(plan, "plate_to_x_mm", plate_l)
    if p["plate_from_x_mm"] != 0.0:
        raise ValueError("plate_from_x_mm: the strip's left end is flush with the plate's")

    # The paths, in the work frame.
    plunge = feed * p["plunge_feed_fraction"]
    _agree(plan, "plunge_feed_mm_min", plunge)
    work_elements: list[dict[str, Any]] = []
    lines: list[str] = [f"G0 Z{_r(top + clear):.3f}"]
    hole_centres = []
    leads = []
    minutes = 0.0

    def descend(x: float, y: float, z: float, word: str) -> None:
        lines.extend(
            [
                f"G0 X{_r(x):.3f} Y{_r(y):.3f}",
                f"G0 Z{_r(top + SAFE_MM):.3f}",
                f"G1 Z{z:.3f} F{{{word}}}",
            ]
        )

    for k, hole in enumerate(holes, 1):
        hx, hy, _hz = hole["at"]
        c = (hx + shift[0], hy + shift[1])
        hole_centres.append(c)
        work_elements += _hole(f"hole {k}", c, hole_r, hole_tol)
        leads.append({"centre": [_r(c[0]), _r(c[1])], "radius": ring, "levels": levels})
        cx, cy = _r(c[0]), _r(c[1])
        for z in levels:
            # Plunged inside the finish circle, out on the tangent lead to the
            # finish circle's bottom, round that once, up.
            descend(cx + entry_r, cy, z, "plunge")
            lines.append(
                f"G2 X{cx:.3f} Y{_r(cy - ring):.3f} I{_r(-entry_r):.3f} J{_r(lead_j):.3f} F{{feed}}"
            )
            start = (cx, _r(cy - ring))
            for n in range(1, HOLE_ARCS + 1):
                a = -math.pi / 2 - 2 * math.pi * n / HOLE_ARCS
                end = (_r(cx + ring * math.cos(a)), _r(cy + ring * math.sin(a)))
                lines.append(
                    f"G2 X{end[0]:.3f} Y{end[1]:.3f} I{_r(cx - start[0]):.3f}"
                    f" J{_r(cy - start[1]):.3f} F{{feed}}"
                )
                start = end
            lines.append(f"G0 Z{_r(top + clear):.3f}")
            minutes += (top + SAFE_MM - z) / plunge + (2 * math.pi * ring + 2 * ring) / feed
            minutes += 2 * clear / RAPID_MM_MIN

    # The outline: down off the spoil plate's end, in through the strip's
    # left margin to the middle of the plate's left edge, round at each
    # level, back out the way it came.
    tol = BAND_FRACTION * min(
        f["outline"]["width"][1] - f["outline"]["width"][0],
        f["outline"]["height"][1] - f["outline"]["height"][0],
    ) / 2
    count_v = len(outline)
    for k in range(count_v):
        a, b = outline[k], outline[(k + 1) % count_v]
        work_elements.append(
            {
                "name": f"outline edge {k + 1}",
                "start": [a[0] + shift[0], a[1] + shift[1]],
                "end": [b[0] + shift[0], b[1] + shift[1]],
                "tol": tol,
            }
        )
    segs = _offset_polygon(outline, r)
    loop_lines, loop_length = _moves(segs, shift)
    sx, sy = _r(segs[0][1][0] + shift[0]), _r(segs[0][1][1] + shift[1])
    leads.append(
        {"centre": [_r((entry_x + sx) / 2), sy], "radius": (sx - entry_x) / 2, "levels": levels}
    )
    descend(entry_x, sy, levels[0], "feed")
    for n, z in enumerate(levels):
        if n:
            lines.append(f"G1 Z{z:.3f} F{{feed}}")
        lines.append(f"G1 X{sx:.3f} Y{sy:.3f} F{{feed}}")
        lines.extend(loop_lines)
        lines.append(f"G1 X{_r(entry_x):.3f} Y{sy:.3f} F{{feed}}")
        minutes += (loop_length + 2 * (sx - entry_x) + step) / feed
    lines.append(f"G0 Z{_r(top + clear):.3f}")
    minutes += (top + SAFE_MM - levels[0]) / feed
    # The sheet prints the run rounded up to the minute.
    if math.ceil(minutes) != p["run_minutes"]:
        raise ValueError(
            f"process.run_minutes {p['run_minutes']}, the recipe estimates {minutes:.2f} min"
        )

    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")
    names = {t["id"]: t["name"] for t in plan["tools"]}
    jobs = [
        {
            "tool": "em-sixteenth",
            "dia": dia,
            "shape": "endmill",
            "flutes": flutes,
            "rpm": rpm,
            "feed": feed,
            "plunge": plunge,
            "frame": "plate",
            "label": "sheet",
            "stock": ((0.0, blank_l), (-blank_w, 0.0), (stack, top)),
            "ops": [["sheet", "holes and outline", lines]],
        }
    ]
    # The model's decorated face (model Z0) is up: the sheet's top at the
    # nominal stack plus its nominal thickness.
    frames = {
        "plate": {
            "origin": [-shift[0], -shift[1], -(stack + sheet_t)],
            "axes": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
        }
    }
    t = numbers["em-sixteenth"]
    name = PROGRAMS[0][0]
    expect = [
        [name, "tool_changes", {"z_top": top, "tools": [t], "loads_first": True}],
        [name, "spindle", {"rpm": [[rpm]]}],
        [name, "pauses", {"z_top": top, "count": 0}],
        [name, "depth", {"z_min": levels[-1]}],
        [name, "rapids_clear", {"z_top": top}],
        [name, "air_feed", {"z_top": top}],
        [
            name,
            "outline",
            {
                "elements": work_elements,
                "passes": [{"offset": r, "levels": levels}],
                "z_top": top,
                "leads": leads,
                "cut": "conventional",
                "part": "left",
            },
        ],
        [name, "cleared", {"points": hole_centres, "radius": r, "z": levels[-1]}],
        [name, "keep_out", {"radius": r, "boxes": boxes}],
    ]
    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides={name: {"parallel_height": p["parallel_height_mm"]}},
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
        "levels": levels,
        "shift": list(shift),
        "outline": [list(v) for v in outline],
        "hole_centres": [list(c) for c in hole_centres],
        "first_plunge": [_r(hole_centres[0][0] + entry_r), _r(hole_centres[0][1])],
        "minutes": minutes,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job;
    returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(doc, f"Nameplate {key}", ctx["step"], frame["origin"], frame["axes"])
        for key, frame in ctx["frames"].items()
    }
    ops: dict[str, Any] = {}
    for section in ctx["jobs"]:
        target = rt.job(doc, section["label"], [models[section["frame"]]], section["stock"])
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

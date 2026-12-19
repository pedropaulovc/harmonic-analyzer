"""FreeCAD CAM recipe for MHA-MS-02, the measuring-stick stop block.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The block's sizes come
from the feature export (its envelope, the rebate, its R.003 MAX roof-to-back
corner, the roof chamfers, the thumb hole and the two plate holes); the bar, the skims,
face levels, the rebate's aims and steps, the chamfer offset, spots, pecks,
tap reaches and the holding from ``plan.toml`` ``[parameters]`` and
``milling_cuts``; cutter diameters, speeds and feeds from the shop
(``shop/``). Every path is written here (``rt.custom``): straight lines a
recipe can state exactly. Typed here, because neither record carries them:
the #2 centre drill's catalogue geometry (it sets the spot depth), the twist
drills' 118° point, the machine's Z top for the tap files' retract, the
approach, safe and clearance heights, the face overhang and the vise jaws'
depth (keep-out shapes only).

Route (plan text in ``plan.toml``): a slice of the 3/4 × 1-1/4 C360 bar,
the bar's 1-1/4 width along the block's length X, its 3/4 thickness the
height Y, the sawn slice the depth Z. Each vise setup's parallels follow
rule T-grip (owner ruling 2026-12-12: the lowest cut at least 1/8 in over
the jaw tops, on the owned parallel that leaves the least such air; the
plan's Grip note). Lying on 1-3/8 in parallels: ms-stop-block-01-back skims
the sawn back face; on 1-1/4 in parallels, ms-stop-block-02-edge puts the
machined back face on the fixed jaw with the 1/8 in vise rod on the raw sawn
face to skim the locating edge square to the back face; on 1-1/2 in
parallels, ms-stop-block-03-mating puts the machined back face down and
machined locating edge on the fixed jaw with the vise rod on the raw top to
face the mating face to the depth parallel to the back face; on 1-3/8 in
parallels, ms-stop-block-04-height grips the parallel mating and back faces
flat to face the top to the height. Upright on 3/4 in parallels, gripped
flat on the parallel back and mating faces with the top face squared to the
fixed jaw's top with the 12 in combination square: ms-stop-block-05-end-skim
skims end L square to both back and top. On 1-1/2 in parallels, mating face
up, gripped across the skimmed width with skimmed end L on the fixed jaw and
the vise rod on the raw far end (the waste beyond both final ends):
ms-stop-block-06-rebate mills the rebate and its R.003 MAX roof-to-back
corner directly with the square 1/8 in carbide end mill, stopping short of
both ends, so the roof is never squeezed by the jaws. Upright, gripped on
the mating and back faces: ms-stop-block-07-locating-end on 1 in parallels
faces the locating end and chamfers its roof corner,
ms-stop-block-08-far-end on 1-1/8 in parallels the far end to the length.
Lying on 1-1/2 in parallels, the locating edge down and the top face up:
ms-stop-block-09-far-chamfer chamfers the far end's roof corner (upright, the
finished far end stands too little over the jaws for the chamfer mill's point:
issue #3607). Lying, locating edge up: ms-stop-block-10-thumb spots and drills
the thumb hole into the rebate; ms-stop-block-11-thumb-tap brings the tap guide
over it. After MHA-MS-03's pair pilot: ms-stop-block-12-plate-tap-1 and
ms-stop-block-13-plate-tap-2 bring it over each plate hole.

Work stop (owner ruling 2026-11-24, on the column clamp's sheet: "Yes, use
the work stop for X0"): set on the TOP face in Setup 6 after its X0 touch,
the owned work stop's rod lies centred between the jaws against TOP on the
left through Setup 9, so files 05-08 share one X0. The rod is a keep-out of
those four files, with the plan's clearance above its highest top
(``_stop_rod``); its band is refused if its underside would meet a later
setup's taller parallels.

Work frames (G54), each set in its setup; model frame x along the length
from the locating end, y up from the locating edge, z into the block from
the mating face:
- ms-stop-block-01-back: X0 the bar's left end, Y0 the fixed jaw's face, Z0 the
  faced back face.
- ms-stop-block-02-edge: X0 left end (L), Y0 fixed jaw (back face), Z0 the
  faced locating edge.
- ms-stop-block-03-mating: X0 left end (L), Y0 fixed jaw (locating edge), Z0
  the parallels' top (the back face).
- ms-stop-block-04-height: X0 left end (L), Y0 fixed jaw (mating face), Z0 the
  parallels' top (the locating edge).
- ms-stop-block-05-end-skim: X0 the top face (left), Y0 the fixed jaw's face
  (the back face), Z0 the parallels' top (the bar's far end).
- ms-stop-block-06-rebate: X0 the top face (left), Y0 the fixed jaw's face
  (skimmed end L), Z0 the mating face; +Y toward the fixed jaw.
- ms-stop-block-07-locating-end/ms-stop-block-08-far-end: X0 the top face
  (left), Y0 the fixed jaw's face, Z0 the parallels' top.
- ms-stop-block-09-far-chamfer: X0 the far end (right, the part to -X), Y0 the
  fixed jaw's face (the mating face), Z0 the parallels' top (the locating edge).
- ms-stop-block-10-thumb/ms-stop-block-11-thumb-tap: X0 the locating end
  (right, the part to -X), Y0 the fixed jaw's face (the mating face), Z0 the
  parallels' top (the top face).
- ms-stop-block-12-plate-tap-1/ms-stop-block-13-plate-tap-2: X0 the locating
  edge (right, the part to -X), Y0 the fixed jaw's face (the locating end).

Toolpath rules (owner rulings 2026-11-16): faces zigzag (ball screws),
plunges beside the stock at the cutting feed, real G0 above the stock. The
holes are tapped by hand (FluidNC cannot rigid-tap; owner, Pedro,
2026-11-17), the T-handle wrench's centre hole on the spring point of the
Fisher tap guide in the 1/2 in R8 collet (owner, Pedro, 2026-11-21: "use
https://littlemachineshop.com/products/tap-guide-fisher?variant=45472915226805
on r8 0.5 collet"), spindle off, the operator jogging Z down to push the
point home; each tap stop is a file of its
own that ends with M30 over its hole (FluidNC refuses jogs in an M0 hold,
http://wiki.fluidnc.com/en/features/single_block_mode).
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "ms_stop_block"
COMMENT = "MHA-MS-02 stop block"
# Programs in order, each listing its operation keys. A program whose keys
# are grouped in tuples is one section per group (a FreeCAD Job, or a manual
# section), joined at M6 tool changes.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("ms-stop-block-01-back", ("back_face",)),
    ("ms-stop-block-02-edge", ("locating_edge",)),
    ("ms-stop-block-03-mating", ("mating_face",)),
    ("ms-stop-block-04-height", ("top_face",)),
    ("ms-stop-block-05-end-skim", ("locating_end_skim",)),
    ("ms-stop-block-06-rebate", ("rebate",)),
    ("ms-stop-block-07-locating-end", (("locating_end",), ("locating_chamfer",))),
    ("ms-stop-block-08-far-end", ("far_end",)),
    ("ms-stop-block-09-far-chamfer", ("far_chamfer",)),
    ("ms-stop-block-10-thumb", (("thumb_spot",), ("thumb_drill",))),
    ("ms-stop-block-11-thumb-tap", ("tap_thumb",)),
    ("ms-stop-block-12-plate-tap-1", ("tap_plate_1",)),
    ("ms-stop-block-13-plate-tap-2", ("tap_plate_2",)),
)
# Every program loads its own first tool (M6, the tool setter): each setup
# starts on whatever the mill last held.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task on a vise setup whose parallels break it.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the saw, the taps and the files are not).
CAM_TOOLS = (
    "em-half",
    "em-eighth",
    "chamfer",
    "spot",
    "drill-43",
    "tap-guide",
)
IN = 25.4
# ANSI #2 combined drill and countersink, 60° included: the shop record names
# the tool, not its geometry.
CENTRE_DRILL = {
    "pilot_mm": 0.078125 * IN,
    "pilot_length_mm": 0.078125 * IN,
    "body_mm": 0.1875 * IN,
    "point_deg": 60.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# The chamfer mill's included angle (shop: "90 Degree Cut"), taken as a sharp
# point; the plan's first-corner check catches a tip flat.
CHAMFER_DEG = 90.0
# A tap file's first motion: G53 G0 to machine Z0, the homed top (FluidNC
# sets an axis's machine position to its homing mpos_mm, default 0, and Z
# homes up); the owner (Pedro) confirmed it, answered in person 2026-11-21
# (cnc rulings record): machine Z = 0 is the top of travel after homing.
MACHINE_Z_TOP_MM = 0.0
# Face and chamfer passes start and finish this far clear of the stock.
APPROACH_MM = 2.54
# The end mill's flat end reaches at least this far past both faces the jaws
# grip (_cam_face.stations lays the passes out).
FACE_OVERHANG_MM = 0.5
# Plunges and drill R planes start this far above the stock top.
SAFE_MM = 1.0
# Moves between cuts run this far above the stock top.
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the gripped face.
JAW_DEPTH_MM = IN
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# Class ZZ minus pin gauges (the shop's sets): a pin is up to this under its
# marked size, never over.
PIN_MINUS_MM = 0.0002 * IN
# The least wall a cutter test hole keeps to the slice's faces, the final
# end, the rebate and the other test hole.
TEST_WALL_MM = 0.75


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


def _setting(
    plan: dict[str, Any], shop: dict[str, Any], cut: str
) -> tuple[float, float]:
    """(rpm, mm/min) of the shop setting the operation holding ``cut`` names:
    its chip load × flutes × rpm, or its stated in/min feed. A cut that
    states its own rpm and feed must agree."""
    op, record_cut = _op_with_cut(plan, cut)
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    if "chip_load_mm_per_tooth" in record:
        feed = record["chip_load_mm_per_tooth"] * record["flutes"] * rpm
    else:
        value, unit = record["feed"].split()
        if unit != "in/min":
            raise ValueError(
                f"settings.{op['settings']}: feed {record['feed']!r} is not in/min"
            )
        feed = float(value) * IN
    for key, expected in (("rpm", rpm), ("feed_mm_min", feed)):
        if key in record_cut and not math.isclose(
            _cut(plan, cut, key), expected, abs_tol=1e-3
        ):
            raise ValueError(
                f"'{cut}' {key} {_cut(plan, cut, key):g} is not its setting's {expected:g}"
            )
    return rpm, feed


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _levels(top: float, bottom: float, max_step: float) -> list[float]:
    """Equal step-down levels no deeper than ``max_step`` from ``top`` to
    ``bottom``, ``bottom`` last."""
    n = math.ceil((top - bottom) / max_step - 1e-9)
    return [top - (top - bottom) * (k + 1) / n for k in range(n - 1)] + [bottom]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


# How far the work stop's rod is taken to run out from the face it touches
# (a keep-out shape only; the owned stop's rod is 10 in).
STOP_REACH_MM = 4 * IN


def _stop_rod(p: dict[str, Any], y: tuple[float, float], base: float) -> dict[str, Any]:
    """The work stop's rod as a keep-out (owner ruling 2026-11-24: "Yes, use
    the work stop for X0"): anywhere between the jaws (``y``), out from X0 on
    the left (the TOP face), from Setup 6's parallels' top (``base`` in the
    program's frame) up to the plan's highest rod top, and above that the
    clearance the plan promises (process.stop_clear_min_mm): a cutter that
    comes nearer the rod's top than that is a finding."""
    top = base + p["stop_rod_top_max_mm"] + p["stop_clear_min_mm"]
    return _box("work stop rod", (-STOP_REACH_MM, 0.0), y, top)


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _close(a: float, b: float, what: str) -> None:
    if not math.isclose(a, b, abs_tol=1e-3):
        raise ValueError(f"{what} {a:g}, expected {b:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth below the surface at which the #2 centre drill's 60° countersink
    reaches ``dia``; refused unless it is between the pilot and the body."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(
            f"spot Ø{dia:.3f} is not between the pilot Ø{pilot:.3f} and the body Ø{body:.3f}"
        )
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _spot(xy: tuple[float, float], top: float, z: float, clear: float) -> list[str]:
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
    """Drill from ``top`` to ``tip`` in pecks of ``peck`` with a full retract
    to the R plane and a rapid back to just above the last peck. Moves to and
    from the hole run at ``clear``."""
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


def _face(
    levels: list[float], top: float, x: tuple[float, float], ys: list[float]
) -> list[str]:
    """Zigzag faces at ``levels``: at each, one X pass per Y in ``ys`` from
    beyond ``x[0]`` to beyond ``x[1]`` and back, alternating; every plunge,
    level change and stepover beside the stock."""
    clear = _r(top + CLEAR_MM)
    x0, x1 = _r(x[0]), _r(x[1])
    lines = [
        f"G0 Z{clear:.3f}",
        f"G0 X{x0:.3f} Y{ys[0]:.3f}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
    ]
    for z in levels:
        lines.append(f"G1 Z{_r(z):.3f} F{{feed}}")
        for k, y in enumerate(ys):
            if k:
                lines.append(f"G1 Y{y:.3f} F{{feed}}")
            lines.append(f"G1 X{x1 if k % 2 == 0 else x0:.3f} F{{feed}}")
        if len(ys) % 2:
            lines.append(f"G1 X{x0:.3f} F{{feed}}")
        if z != levels[-1]:
            lines.append(f"G1 Y{ys[0]:.3f} F{{feed}}")
    return lines + [f"G0 Z{clear:.3f}"]


def _slot(
    x: float, ys: tuple[float, float], levels: list[float], entry: float | None
) -> tuple[list[str], float]:
    """A slot along Y at ``x``: plunged at alternate ends to each level (at
    the plunge feed), cut end to end at each. With ``entry`` the cutter first
    feeds down an open rebate to that Z. Returns the lines and the Y it ends
    at, still down."""
    ends = (_r(ys[0]), _r(ys[1]))
    lines = [f"G0 X{_r(x):.3f} Y{ends[0]:.3f}", f"G0 Z{SAFE_MM:.3f}"]
    if entry is not None:
        lines.append(f"G1 Z{_r(entry):.3f} F{{feed}}")
    for k, z in enumerate(levels):
        lines.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
        lines.append(f"G1 Y{ends[(k + 1) % 2]:.3f} F{{feed}}")
    return lines, ends[len(levels) % 2]


def _chamfer(
    x: float, ys: tuple[float, float], top: float, tip: float, start_top: float
) -> list[str]:
    """One straight chamfer pass along Y at ``x``, the tip at ``tip``,
    plunged beside the stock, whose top is now ``top``; the tool change finds
    it at ``start_top``, the program's starting stock top, so the move over
    to the pass runs above that."""
    clear = _r(start_top + CLEAR_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{_r(x):.3f} Y{_r(ys[0]):.3f}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
        f"G1 Z{_r(tip):.3f} F{{plunge}}",
        f"G1 Y{_r(ys[1]):.3f} F{{feed}}",
        f"G0 Z{clear:.3f}",
    ]


def _det(rows: list[list[float]]) -> float:
    (a, b, c), (d, e, f), (g, h, i) = rows
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    f = features["features"]
    p = plan["parameters"]

    def plane(name: str) -> float:
        return f[name]["plane"]["value"]

    length = plane("far_end") - plane("locating_end")
    height = plane("top_face") - plane("locating_edge")
    depth = plane("back_face") - plane("mating_face")
    for name, key, value in (
        ("far_end", "length", length),
        ("top_face", "height", height),
    ):
        band = f[name][key]
        if not band[0] <= value <= band[1]:
            raise ValueError(
                f"model {key} {value:.4f} is outside the printed band {band}"
            )
    if any(plane(n) != 0.0 for n in ("locating_end", "locating_edge", "mating_face")):
        raise ValueError(
            "expected the locating end, locating edge and mating face at 0"
        )

    # The rebate (model frame): open to the mating face, the roof over it,
    # its back at the rebate width from the mating face, its roof-to-back
    # inside corner R.003 MAX cut directly by the square 1/8 in end mill.
    # Aims: each band's middle.
    def mid(band: list[float]) -> float:
        return (band[0] + band[1]) / 2

    ceiling = height - mid(f["rebate_ceiling"]["roof_thickness"])
    # The ceiling's roughness in microinches, the inch drawing's unit.
    _agree(plan, "ceiling_ra_uin", round(f["rebate_ceiling"]["finish_ra"] / 0.0254))
    slot_height = mid(f["rebate_floor"]["rebate_height"])
    floor = ceiling - slot_height
    slot_depth = mid(f["rebate_back"]["rebate_width"])
    corner_r_max = f["rebate_corner"]["corner_radius_max_design"]
    if not 0.0 < corner_r_max <= 0.127 + 1e-9:
        raise ValueError(
            f"rebate_corner corner_radius_max_design {corner_r_max:g} is out of bounds"
        )
    _agree(plan, "roof_aim_mm", height - ceiling)
    _agree(plan, "rebate_height_aim_mm", slot_height)
    _agree(plan, "rebate_depth_aim_mm", slot_depth)
    back_wall = f["back_face"]["back_wall"]
    rebate_width = f["rebate_back"]["rebate_width"]
    _agree(plan, "thickness_min_mm", rebate_width[1] + back_wall[0])
    _agree(plan, "thickness_max_mm", rebate_width[0] + back_wall[1])
    # ms-stop-block-03-mating faces to the window's middle: at +.010/0 on the rebate (owner
    # ruling 2026-11-21) the window's floor is the model's (.48) REF depth,
    # so facing to the model would aim at the reject edge.
    _agree(
        plan, "thickness_aim_mm", (p["thickness_min_mm"] + p["thickness_max_mm"]) / 2
    )
    aim = p["thickness_aim_mm"]
    # The 1/8 in end mill's tip above the parallels at the rebate's back, on the
    # thinnest accepted block.
    _agree(
        plan,
        "rebate_back_height_mm",
        p["thickness_min_mm"] - p["rebate_depth_aim_mm"],
    )
    if not p["thickness_min_mm"] - 1e-6 <= depth <= p["thickness_max_mm"] + 1e-6:
        raise ValueError(f"the model's depth {depth:.3f} is outside the thickness band")

    # The bar: its 1-1/4 width along X, its 3/4 thickness along Y, the sawn
    # slice along Z; ms-stop-block-05-end-skim takes end_skim off end L, then
    # the final ends sit equally inside the skimmed bar's ends.
    bar_x, bar_y = p["bar_width_mm"], p["bar_thickness_mm"]
    _close(bar_x, p["blank_x_in"] * IN, "process.bar_width_mm")
    _close(bar_y, p["blank_y_in"] * IN, "process.bar_thickness_mm")
    slice_min, slice_max = p["blank_z_min_mm"], p["blank_z_max_mm"]
    _close(slice_max, p["blank_z_in"] * IN, "process.blank_z_max_mm")
    back_skim, edge_skim = p["back_skim_mm"], p["edge_skim_mm"]
    end_skim = p["end_skim_mm"]
    bar_after_skim = bar_x - end_skim
    _agree(plan, "bar_after_skim_mm", bar_after_skim)
    trim = (bar_after_skim - length) / 2
    _agree(plan, "end_trim_mm", trim)
    raw_l = trim + end_skim
    if slice_min - back_skim < aim + 0.5:
        raise ValueError(
            f"the shortest slice less the skim, {slice_min - back_skim:.3f}, leaves under .5 mm to face to the depth"
        )
    if bar_y - edge_skim < height:
        raise ValueError("the bar's thickness less the edge skim is under the height")
    mating_top = slice_max - back_skim
    _agree(plan, "mating_top_max_mm", mating_top)
    height_top = bar_y - edge_skim
    _agree(plan, "height_top_mm", height_top)
    far_top = bar_after_skim - trim
    _agree(plan, "far_top_mm", far_top)

    # Holding (rule T-grip, the plan's Grip note): each setup's parallels
    # leave its lowest cut at least 1/8 in over the jaw tops, on the owned
    # height that grips deepest. Grips: jaw height less them, each agreed
    # with the plan's restatement.
    jaw_h, jaw_w = p["vise_jaw_height_mm"], p["vise_jaw_width_mm"]
    rod_d = p["vise_rod_dia_mm"]
    _close(rod_d, 0.125 * IN, "process.vise_rod_dia_mm")
    grips = {}
    for grip, parallels in (
        ("back_grip_mm", "back_riser_height_mm"),
        ("edge_grip_mm", "edge_riser_height_mm"),
        ("lying_grip_mm", "riser_height_mm"),
        ("height_grip_mm", "height_riser_height_mm"),
        ("end_grip_mm", "end_parallel_height_mm"),
        ("upright_grip_mm", "parallel_height_mm"),
        ("far_grip_mm", "far_parallel_height_mm"),
    ):
        grips[grip] = jaw_h - p[parallels]
        _agree(plan, grip, grips[grip])
    lying_grip, upright_grip = grips["lying_grip_mm"], grips["upright_grip_mm"]
    for key, along in (
        ("vise_bar_inset_mm", bar_x),
        ("vise_height_inset_mm", height),
        ("vise_length_inset_mm", length),
    ):
        _agree(plan, key, -(jaw_w - along) / 2)
    # The work stop's rod (the plan's [parameters] stop_*), set on the TOP
    # face in Setup 6 over its 3/4 in parallels and left through Setup 9:
    # its underside on or over the tallest parallels it later stands over
    # (beside the fixed-jaw parallel it cannot drop between them and still
    # pass between the upright jaws, the depth apart), its tip on the TOP
    # face in each of those setups.
    stop_base = p["end_parallel_height_mm"]
    rod_low, rod_high = p["stop_rod_top_min_mm"], p["stop_rod_top_max_mm"]
    rod_steps = [
        p[key] - stop_base
        for key in ("riser_height_mm", "parallel_height_mm", "far_parallel_height_mm")
    ]
    if not (
        p["stop_rod_dia_mm"] + max(rod_steps) <= rod_low + 1e-6 < rod_high
        and p["stop_rod_dia_mm"] < depth
    ):
        raise ValueError(
            f"the stop rod's top band {rod_low:.3f}-{rod_high:.3f} over Setup 6's "
            f"parallels leaves its underside under a later setup's, "
            f"{max(rod_steps):.3f} higher, or it does not pass between the upright jaws"
        )

    # Cutters.
    em = _shop_tool(plan, shop, "em-half")["diameter_mm"]
    e8 = _shop_tool(plan, shop, "em-eighth")["diameter_mm"]
    d43 = _shop_tool(plan, shop, "drill-43")["diameter_mm"]
    em_r, e8_r = em / 2, e8 / 2
    for name in (
        "back face",
        "locating edge",
        "mating face",
        "top face",
        "locating end skim",
        "locating end",
        "far end",
    ):
        _close(_cut(plan, name, "cutter_dia_mm"), em, f"'{name}' cutter_dia_mm")
    for name in ("rebate", "rebate walls"):
        _close(_cut(plan, name, "cutter_dia_mm"), e8, f"'{name}' cutter_dia_mm")
    if e8 >= slot_height:
        raise ValueError("the rebate cutter is not under the rebate height")
    woc = p["face_stepover_max_mm"]
    import _cam_face

    corner = _cam_face.corner_mm(next(t["ref"] for t in plan["tools"] if t["id"] == "em-half"))
    if woc > em / 2 + 1e-9:
        raise ValueError("face_stepover_max_mm is over half the face cutter")
    face_rpm, face_feed = _setting(plan, shop, "back face")
    for name in (
        "locating edge",
        "mating face",
        "top face",
        "locating end skim",
        "locating end",
        "far end",
    ):
        if _setting(plan, shop, name) != (face_rpm, face_feed):
            raise ValueError(f"'{name}' runs at another setting than 'back face'")
    step = p["face_step_max_mm"]
    mating_levels = _levels(mating_top, aim, step)
    height_levels = _levels(height_top, height, step)
    locating_levels = _levels(bar_after_skim, far_top, step)
    far_levels = _levels(far_top, length, step)
    for name, levels, top, bottom in (
        ("mating face", mating_levels, mating_top, aim),
        ("top face", height_levels, height_top, height),
        ("locating end", locating_levels, bar_after_skim, far_top),
        ("far end", far_levels, far_top, length),
    ):
        doc = (top - bottom) / len(levels)
        if doc > _cut(plan, name, "axial_doc_mm") + 1e-9:
            raise ValueError(f"'{name}' levels of {doc:.3f} exceed its axial_doc_mm")
    for name, skim in (
        ("back face", back_skim),
        ("locating edge", edge_skim),
        ("locating end skim", end_skim),
    ):
        _close(_cut(plan, name, "axial_doc_mm"), skim, f"'{name}' axial_doc_mm")
    for name in (
        "back face",
        "locating edge",
        "mating face",
        "top face",
        "locating end skim",
        "locating end",
        "far end",
    ):
        if _cut(plan, name, "radial_woc_mm") > woc + 1e-9:
            raise ValueError(
                f"'{name}' radial_woc_mm is over process.face_stepover_max_mm"
            )

    # ms-stop-block-06-rebate, the rebate: machine X = height - y (X0 the top face), Y = -(x +
    # trim) (Y0 skimmed end L), Z = -z (Z0 the mating face).
    x_ceiling, x_floor = height - ceiling, height - floor
    x_centre = (x_ceiling + x_floor) / 2
    _agree(plan, "rebate_centre_x_mm", x_centre)
    tab = p["rebate_tab_mm"]
    slot_ys = (-(tab + e8_r), -(bar_after_skim - tab - e8_r))
    # The rebate stops ``tab`` short of the bar's ends, both in the waste
    # the end facing removes: at least 1 mm past each final end.
    if tab > trim - 1.0:
        raise ValueError("the rebate does not run at least 1 mm past each final end")
    rebate_rpm, rebate_feed = _setting(plan, shop, "rebate")
    if _setting(plan, shop, "rebate walls") != (rebate_rpm, rebate_feed):
        raise ValueError("'rebate walls' runs at another setting than 'rebate'")
    rebate_levels = _levels(0.0, -slot_depth, p["rebate_step_mm"])
    _close(
        _cut(plan, "rebate", "axial_doc_mm"),
        p["rebate_step_mm"],
        "'rebate' axial_doc_mm",
    )
    wall = (slot_height - e8) / 2
    _agree(plan, "rebate_wall_mm", wall)
    _close(
        _cut(plan, "rebate walls", "radial_woc_mm"),
        p["rebate_wall_mm"],
        "'rebate walls' radial_woc_mm",
    )
    _close(
        _cut(plan, "rebate walls", "axial_doc_mm"),
        p["rebate_depth_aim_mm"],
        "'rebate walls' axial_doc_mm",
    )
    x_ceiling_pass = x_ceiling + e8_r
    x_floor_pass = x_floor - e8_r
    rough, end = _slot(x_centre, slot_ys, rebate_levels, None)
    # Finish both walls full depth, each climbing (ball screws): the floor
    # wall running +Y, the ceiling wall -Y, from whichever end the rough
    # ended at.
    near, far = _r(slot_ys[0]), _r(slot_ys[1])
    if end == far:
        walls = [
            f"G1 X{_r(x_floor_pass):.3f} F{{feed}}",
            f"G1 Y{near:.3f} F{{feed}}",
            f"G1 X{_r(x_ceiling_pass):.3f} F{{feed}}",
            f"G1 Y{far:.3f} F{{feed}}",
        ]
    else:
        walls = [
            f"G1 X{_r(x_ceiling_pass):.3f} F{{feed}}",
            f"G1 Y{far:.3f} F{{feed}}",
            f"G1 X{_r(x_floor_pass):.3f} F{{feed}}",
            f"G1 Y{near:.3f} F{{feed}}",
        ]
    rebate_lines = [f"G0 Z{CLEAR_MM:.3f}", *rough, *walls, f"G0 Z{CLEAR_MM:.3f}"]
    # Setup 7 gauges the 3-flute 1/8 in cutter by a test plunge in the waste
    # end, read with one minus pin: at its most not over the largest good
    # cut, it must not enter. Only an oversize cut is gauged: it would leave
    # the rebate over its band, past rework, while an undersize one leaves
    # the height under, which the floor wall's recut makes up. The 1/8 in
    # cut's band is the rebate band less the two wall passes (the walls run
    # at the nominal cutter's offsets); the plunge feeds at the program's
    # plunge feed.
    rebate_band = f["rebate_floor"]["rebate_height"]
    slot_cut = (
        rebate_band[0] - (slot_height - e8),
        rebate_band[1] - (slot_height - e8),
    )
    _agree(plan, "slot_cut_min_mm", slot_cut[0])
    _agree(plan, "slot_cut_max_mm", slot_cut[1])
    nogo = math.floor(round(slot_cut[1] / IN * 1000, 6)) / 1000
    if not math.isclose(p["slot_nogo_pin_in"], nogo, abs_tol=1e-6):
        raise ValueError(
            f"process.slot_nogo_pin_in {p['slot_nogo_pin_in']:g}, the recipe picks {nogo:.3f}"
        )
    if nogo * IN - PIN_MINUS_MM <= slot_cut[0]:
        raise ValueError("the NO-GO pin, at its least, is not over the slot test cut's least")
    _close(
        _cut(plan, "slot test plunge", "cutter_dia_mm"),
        e8,
        "'slot test plunge' cutter_dia_mm",
    )
    if _setting(plan, shop, "slot test plunge") != (rebate_rpm, rebate_feed):
        raise ValueError("'slot test plunge' runs at another setting than 'rebate'")
    _agree(plan, "slot_test_feed_per_min_mm", rebate_feed / 2)
    # The test hole, at the largest cut the pins pass, sits in the waste end
    # the end facing removes (at test_y_mm from the fixed jaw's face, the
    # retest as far from the moving jaw's), clear of the rebate and of the
    # slice's faces and final end by TEST_WALL_MM, so a pin cannot push a thin
    # web aside.
    _agree(plan, "test_far_y_mm", bar_after_skim - p["test_y_mm"])
    test_x, test_r = p["slot_test_x_mm"], slot_cut[1] / 2
    y, wall = p["test_y_mm"], TEST_WALL_MM - 1e-9
    if not (
        y - test_r >= wall
        and trim - (y + test_r) >= wall
        and test_x - test_r - x_floor >= wall
        and height - (test_x + test_r) >= wall
    ):
        raise ValueError(
            f"the test hole at X{test_x:g} is not {TEST_WALL_MM} mm inside the waste end"
        )

    # ms-stop-block-07-locating-end/ms-stop-block-08-far-end, the ends, and ms-stop-block-07-locating-end's roof chamfer: machine X = height - y (the
    # top face at X0), the faces along X, Y across [-depth, 0]; the chamfer
    # mill's axis offset outside the top face, its point below the end so
    # the cone cuts the printed leg on both faces. ms-stop-block-09-far-chamfer chamfers the far
    # corner lying, top face up: its axis offset outside the far end (X0),
    # its point the same depth below the top face.
    chamfer_rpm, chamfer_feed = _setting(plan, shop, "locating chamfer")
    if _setting(plan, shop, "far chamfer") != (chamfer_rpm, chamfer_feed):
        raise ValueError(
            "'far chamfer' runs at another setting than 'locating chamfer'"
        )
    leg = f["roof_chamfer_1"]["size_nominal"]
    if f["roof_chamfer_2"]["size_nominal"] != leg:
        raise ValueError("the two roof chamfers differ")
    offset = p["chamfer_offset_mm"]
    tip_depth = (leg + offset) / math.tan(math.radians(CHAMFER_DEG / 2))
    _agree(plan, "chamfer_tip_depth_mm", tip_depth)
    chamfer_ys = (tip_depth + APPROACH_MM, -depth - tip_depth - APPROACH_MM)

    # ms-stop-block-10-thumb, the thumb hole from the locating edge into the rebate: machine
    # X = -x, Y = -z, Z = height - y.
    thumb = f["thumb_tap"]
    if thumb["axis"] != [0.0, 1.0, 0.0] or thumb["at"][1] != 0.0:
        raise ValueError("thumb_tap: expected along +y from the locating edge")
    if not math.isclose(d43, thumb["nominal_dia"], abs_tol=1e-3):
        raise ValueError(f"#43 Ø{d43} is not the thumb hole's drill {thumb['dia']}")
    thumb_xy = (_r(-thumb["at"][0]), _r(-thumb["at"][2]))
    model_floor = plane("rebate_floor")
    thumb_tip = height - (model_floor + p["thumb_drill_past_mm"] + _point(d43))
    _agree(plan, "thumb_tip_height_mm", thumb_tip)
    if height - thumb_tip >= ceiling - 1.0:
        raise ValueError("the thumb drill's point comes within 1 mm of the roof")
    # The tap stop is set per part from the locating edge: the part's own
    # height H (Op 90) less its own roof R (Ops 150-160) less the clearance, so the
    # point stops that clearance under the roof whatever H and R read inside
    # their bands; it passes the floor by the rebate height less the clearance.
    # thumb_tap_reach_mm is that stop at the nominal H and R.
    clear = p["thumb_tap_roof_clear_mm"]
    if clear < 0.25:
        raise ValueError(
            f"thumb_tap_roof_clear_mm {clear:g} leaves under .010 under the roof"
        )
    if f["rebate_floor"]["rebate_height"][0] - clear <= 0.0:
        raise ValueError(
            "thumb_tap_roof_clear_mm: the tap's point does not pass the rebate floor"
        )
    _agree(
        plan,
        "thumb_tap_reach_mm",
        height - mid(f["rebate_ceiling"]["roof_thickness"]) - clear,
    )
    if p["thumb_tap_reach_mm"] <= model_floor:
        raise ValueError("the thumb tap's reach does not pass the rebate floor")
    spot_rpm, spot_feed = _setting(plan, shop, "thumb spot")
    d43_rpm, d43_feed = _setting(plan, shop, "thumb drill")
    _close(
        _cut(plan, "thumb spot", "cutter_dia_mm"),
        p["spot_dia_mm"],
        "'thumb spot' cutter_dia_mm",
    )
    spot = _spot_depth(p["spot_dia_mm"])
    if p["spot_dia_mm"] >= d43:
        raise ValueError("the spot is not under the #43 drill")
    stated = _op_with_cut(plan, "thumb drill")[0]
    if stated["hole_depth_mm"] != "{{cad.thumb_tap_thru_length_ref}}":
        raise ValueError(
            "'thumb drill' hole_depth_mm is not the thumb hole's through length"
        )
    if stated["peck"] != {"step_mm": p["peck_43_mm"], "retract": "full"}:
        raise ValueError(
            "'thumb drill' peck is not process.peck_43_mm with full retract"
        )

    # ms-stop-block-12-plate-tap-1/ms-stop-block-13-plate-tap-2, the plate holes after MHA-MS-03's pair pilot: machine X =
    # -y (X0 the locating edge), Y = -x (Y0 the locating end).
    plate_xy = []
    for name in ("plate_tap_1", "plate_tap_2"):
        hole = f[name]
        if hole["axis"] != [0.0, 0.0, 1.0] or hole["at"][2] != 0.0:
            raise ValueError(f"{name}: expected into the mating face")
        plate_xy.append((_r(-hole["at"][1]), _r(-hole["at"][0])))
        reach = p["plate_tap_reach_mm"]
        if not hole["thread_depth"][1] < reach < hole["drill_depth"][0]:
            raise ValueError(
                f"{name}: the tap reach is not between the thread and the drilled depth"
            )

    # The tap guide's stack (mg_magnifying_clamp's rule): the spindle-to-
    # table maximum (machines.pm-30mv) less 25.0 to bring the point down,
    # the vise bed, the parallels, the tallest tapping setup (the thumb hole's,
    # the height) and the collet gauge, rounded down to .01 in.
    stack = (
        p["spindle_to_table_mm"]
        - 25.0
        - p["vise_bed_height_mm"]
        - p["riser_height_mm"]
        - height
        - p["r8_collet_gauge_mm"]
    )
    _agree(plan, "tap_stack_max_mm", math.floor(stack / IN * 100) / 100 * IN)

    names = {t["id"]: t["name"] for t in plan["tools"]}
    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    frames = {
        "back": ([-raw_l, bar_y - edge_skim, depth], [[1, 0, 0], [0, 1, 0], [0, 0, 1]]),
        "edge": ([-raw_l, 0.0, depth], [[1, 0, 0], [0, 0, 1], [0, -1, 0]]),
        "mating": ([-raw_l, 0.0, depth], [[1, 0, 0], [0, -1, 0], [0, 0, -1]]),
        "height": ([-raw_l, 0.0, 0.0], [[1, 0, 0], [0, 0, -1], [0, 1, 0]]),
        "end_skim": ([far_top, height, depth], [[0, -1, 0], [0, 0, 1], [-1, 0, 0]]),
        "rebate": ([-trim, height, 0.0], [[0, -1, 0], [-1, 0, 0], [0, 0, -1]]),
        "locating": ([far_top, height, depth], [[0, -1, 0], [0, 0, 1], [-1, 0, 0]]),
        "far": ([0.0, height, 0.0], [[0, -1, 0], [0, 0, -1], [1, 0, 0]]),
        # ms-stop-block-09-far-chamfer: lying as for ms-stop-block-04-height, the far end to the right.
        "far_chamfer": ([length, 0.0, 0.0], [[1, 0, 0], [0, 0, -1], [0, 1, 0]]),
        "thumb": ([0.0, height, 0.0], [[-1, 0, 0], [0, 0, -1], [0, -1, 0]]),
    }
    for key, (_origin, axes) in frames.items():
        if not math.isclose(_det(axes), 1.0):
            raise ValueError(f"frame {key!r} is not right-handed")
    frames = {k: {"origin": o, "axes": a} for k, (o, a) in frames.items()}

    em_tool = {
        "tool": "em-half",
        "dia": em,
        "shape": "endmill",
        "flutes": 3,
        "rpm": face_rpm,
        "feed": face_feed,
        "plunge": face_feed,
    }
    e8_tool = {
        "tool": "em-eighth",
        "dia": e8,
        "shape": "endmill",
        "flutes": 3,
        "rpm": rebate_rpm,
        "feed": rebate_feed,
        "plunge": rebate_feed / 2,
    }
    # FreeCAD's chamfer bit has no tip angle; the posted lines are the
    # recipe's own, so the 90° chamfer mill is carried as a 90° pointed bit.
    chamfer_tool = {
        "tool": "chamfer",
        "dia": _shop_tool(plan, shop, "chamfer")["diameter_mm"],
        "shape": "drill",
        "tip_angle": CHAMFER_DEG,
        "rpm": chamfer_rpm,
        "feed": chamfer_feed,
        "plunge": chamfer_feed / 2,
    }
    spot_tool = {
        "tool": "spot",
        "dia": CENTRE_DRILL["body_mm"],
        "shape": "drill",
        "tip_angle": CENTRE_DRILL["point_deg"],
        "rpm": spot_rpm,
        "feed": spot_feed,
        "plunge": spot_feed,
    }
    d43_tool = {
        "tool": "drill-43",
        "dia": d43,
        "shape": "drill",
        "tip_angle": DRILL_POINT_DEG,
        "rpm": d43_rpm,
        "feed": d43_feed,
        "plunge": d43_feed,
    }

    lying_x = (-em_r - APPROACH_MM, bar_x + em_r + APPROACH_MM)
    upright_x = (-em_r - APPROACH_MM, height + em_r + APPROACH_MM)
    # Cut from the low Y side up, as these faces always have: the layout of
    # the mirrored face, its first pass at the low edge.
    def low_first(low: float) -> list[float]:
        return [0.0 - y for y in _cam_face.stations((0.0, -low), em_r, corner, woc, FACE_OVERHANG_MM)]

    ys_bar = low_first(-bar_y)
    ys_mating_max = low_first(-mating_top)
    ys_height_top = low_first(-height_top)
    ys_depth = low_first(-depth)
    stock = {
        "back": ((0.0, bar_x), (-bar_y, 0.0), (-(slice_max - back_skim), back_skim)),
        "edge": ((0.0, bar_x), (-mating_top, 0.0), (-height_top, edge_skim)),
        "mating": ((0.0, bar_x), (-height_top, 0.0), (0.0, mating_top)),
        "height": ((0.0, bar_x), (-depth, 0.0), (0.0, height_top)),
        "end_skim": ((0.0, height), (-depth, 0.0), (0.0, bar_x)),
        "rebate": ((0.0, height), (-bar_after_skim, 0.0), (-depth, 0.0)),
        "locating": ((0.0, height), (-depth, 0.0), (0.0, bar_after_skim)),
        "far": ((0.0, height), (-depth, 0.0), (0.0, far_top)),
        "far_chamfer": ((-length, 0.0), (-depth, 0.0), (0.0, height)),
        "thumb": ((-length, 0.0), (-depth, 0.0), (0.0, height)),
    }
    locating_tip = far_top - tip_depth
    _agree(plan, "locating_chamfer_tip_mm", locating_tip)
    # ms-stop-block-09-far-chamfer: the point below the top face, lying (Z0 the locating edge).
    far_tip = height - tip_depth
    _agree(plan, "far_chamfer_tip_mm", far_tip)
    jobs = [
        {
            **em_tool,
            "frame": "back",
            "label": "back face",
            "ops": [
                [
                    "back_face",
                    "skim the back face",
                    _face([0.0], back_skim, lying_x, ys_bar),
                ]
            ],
        },
        {
            **em_tool,
            "frame": "edge",
            "label": "locating edge",
            "ops": [
                [
                    "locating_edge",
                    "skim the locating edge",
                    _face([0.0], edge_skim, lying_x, ys_mating_max),
                ]
            ],
        },
        {
            **em_tool,
            "frame": "mating",
            "label": "mating face",
            "ops": [
                [
                    "mating_face",
                    "face the mating face to the depth",
                    _face(mating_levels, mating_top, lying_x, ys_height_top),
                ]
            ],
        },
        {
            **em_tool,
            "frame": "height",
            "label": "top face",
            "ops": [
                [
                    "top_face",
                    "face the top to the height",
                    _face(height_levels, height_top, lying_x, ys_depth),
                ]
            ],
        },
        {
            **em_tool,
            "frame": "end_skim",
            "label": "locating end skim",
            "ops": [
                [
                    "locating_end_skim",
                    "skim end L square to back and top",
                    _face([bar_after_skim], bar_x, upright_x, ys_depth),
                ]
            ],
        },
        {
            **e8_tool,
            "frame": "rebate",
            "label": "rebate",
            "ops": [["rebate", "mill the rebate", rebate_lines]],
        },
        {
            **em_tool,
            "frame": "locating",
            "label": "locating end",
            "ops": [
                [
                    "locating_end",
                    "face the locating end",
                    _face(locating_levels, bar_after_skim, upright_x, ys_depth),
                ]
            ],
        },
        {
            **chamfer_tool,
            "frame": "locating",
            "label": "locating chamfer",
            "ops": [
                [
                    "locating_chamfer",
                    "chamfer the locating end's roof corner",
                    _chamfer(-offset, chamfer_ys, far_top, locating_tip, bar_after_skim),
                ]
            ],
        },
        {
            **em_tool,
            "frame": "far",
            "label": "far end",
            "ops": [
                [
                    "far_end",
                    "face the far end to the length",
                    _face(far_levels, far_top, upright_x, ys_depth),
                ]
            ],
        },
        {
            **chamfer_tool,
            "frame": "far_chamfer",
            "label": "far chamfer",
            "ops": [
                [
                    "far_chamfer",
                    "chamfer the far end's roof corner",
                    _chamfer(offset, chamfer_ys, height, far_tip, height),
                ]
            ],
        },
        {
            **spot_tool,
            "frame": "thumb",
            "label": "thumb spot",
            "ops": [
                [
                    "thumb_spot",
                    "spot the thumb hole",
                    _spot(thumb_xy, height, height - spot, height + CLEAR_MM),
                ]
            ],
        },
        {
            **d43_tool,
            "frame": "thumb",
            "label": "thumb drill",
            "ops": [
                [
                    "thumb_drill",
                    "drill the thumb hole into the rebate",
                    _pecked(
                        thumb_xy, height, thumb_tip, p["peck_43_mm"], height + CLEAR_MM
                    ),
                ]
            ],
        },
    ]
    for job in jobs:
        job["stock"] = stock[job["frame"]]

    # One file per hole to tap: the tap guide loaded by the file's own M6
    # (its %msg names the hole), Z to the machine's top in machine
    # coordinates before any XY, over the hole, M30: the controller ends
    # Idle, so the operator can jog the guide's point down into the wrench.
    manual = {}
    for key, at, what in (
        ("tap_thumb", thumb_xy, "4-40 PLUG TAP IN THE THUMB HOLE"),
        (
            "tap_plate_1",
            plate_xy[0],
            "2-56 PLUG THEN BOTTOMING TAP IN PLATE HOLE 1, NEAR THE LOCATING END",
        ),
        ("tap_plate_2", plate_xy[1], "2-56 PLUG THEN BOTTOMING TAP IN PLATE HOLE 2"),
    ):
        manual[key] = {
            "tool": numbers["tap-guide"],
            "label": names["tap-guide"],
            "setting": f"SPINDLE STAYS OFF. NEXT: {what}",
            "gcode": [
                f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
                f"G0 X{at[0]:.3f} Y{at[1]:.3f}",
                f"({what}. JOG Z DOWN TO PUSH THE GUIDE POINT HOME IN THE WRENCH."
                " TAP BY HAND TO THE NOTED DRO Z, READ WITH THE POINT PUSHED HOME. JOG Z UP CLEAR)",
                "M30",
            ],
            "at": list(at),
        }

    # Keep-outs (machine frame of each program): the jaws, from the gripped
    # faces outward, up to their tops; the part's own finished faces where a
    # cutter works beside them.
    def jaws(
        width: float, along: tuple[float, float], z_top: float
    ) -> list[dict[str, Any]]:
        centre = (along[0] + along[1]) / 2
        x = (centre - jaw_w / 2, centre + jaw_w / 2)
        return [
            _box("fixed jaw", x, (0.0, JAW_DEPTH_MM), z_top),
            _box("moving jaw", x, (-width - JAW_DEPTH_MM, -width), z_top),
        ]

    def jaws_with_rod(
        width: float, along: tuple[float, float], z_top: float, rod_z_top: float
    ) -> list[dict[str, Any]]:
        centre = (along[0] + along[1]) / 2
        x = (centre - jaw_w / 2, centre + jaw_w / 2)
        return [
            _box("fixed jaw", x, (0.0, JAW_DEPTH_MM), z_top),
            _box("vise rod", x, (-width - rod_d, -width), rod_z_top),
            _box("moving jaw", x, (-width - rod_d - JAW_DEPTH_MM, -width - rod_d), z_top),
        ]

    jaws_back = jaws(bar_y, (0.0, bar_x), grips["back_grip_mm"] - (slice_min - back_skim))
    jaws_edge = jaws_with_rod(
        slice_min - back_skim,
        (0.0, bar_x),
        grips["edge_grip_mm"] - height_top,
        rod_d - height_top,
    )
    jaws_mating = jaws_with_rod(height_top, (0.0, bar_x), lying_grip, rod_d)
    jaws_height = jaws(depth, (0.0, bar_x), grips["height_grip_mm"])
    jaws_end_skim = jaws(depth, (0.0, height), grips["end_grip_mm"])
    jaws_upright = jaws(depth, (0.0, height), upright_grip)
    jaws_far = jaws(depth, (0.0, height), grips["far_grip_mm"])
    jaws_thumb = jaws(depth, (-length, 0.0), lying_grip)
    jaws_far_chamfer = jaws(depth, (-length, 0.0), lying_grip)
    # ms-stop-block-06-rebate: gripped across the skimmed bar width, the jaws
    # along machine X; the thinnest accepted block sets their tops highest
    # below Z0, with the 1/8 in vise rod on a third riser against the far end.
    rebate_jaw_top = lying_grip - p["thickness_min_mm"]
    rebate_jaws = jaws_with_rod(
        bar_after_skim,
        (0.0, height),
        rebate_jaw_top,
        rod_d - p["thickness_min_mm"],
    )
    # The work stop's rod on the TOP face (X0, left) in Setups 6-9, its
    # height set over Setup 6's 3/4 in parallels; the rebate's Z0 is the
    # mating face, highest over the parallels on the thinnest block.
    jaws_end_skim.append(_stop_rod(p, (-depth, 0.0), 0.0))
    rebate_jaws.append(
        _stop_rod(p, (-bar_after_skim, 0.0), -rod_steps[0] - p["thickness_min_mm"])
    )
    jaws_upright.append(_stop_rod(p, (-depth, 0.0), -rod_steps[1]))
    jaws_far.append(_stop_rod(p, (-depth, 0.0), -rod_steps[2]))
    roof = _box("roof", (-JAW_DEPTH_MM, x_ceiling), (-bar_after_skim, 0.0), 0.0)
    floor_box = _box(
        "rebate floor", (x_floor, height + JAW_DEPTH_MM), (-bar_after_skim, 0.0), 0.0
    )
    tabs = [
        _box(
            "locating-side tab",
            (-JAW_DEPTH_MM, height + JAW_DEPTH_MM),
            (-tab, 0.0),
            0.0,
        ),
        _box(
            "far-side tab",
            (-JAW_DEPTH_MM, height + JAW_DEPTH_MM),
            (-bar_after_skim, -bar_after_skim + tab),
            0.0,
        ),
    ]
    rebate_back = _box(
        "rebate back",
        (-JAW_DEPTH_MM, height + JAW_DEPTH_MM),
        (-bar_after_skim, 0.0),
        -slot_depth,
    )
    # The rebate cleared at its back, across its height, at both final ends
    # and midway.
    stations = [-trim, -(trim + length / 2), -(trim + length)]
    rebate_points = [
        (x, y) for y in stations for x in (x_ceiling + 1e-3, x_centre, x_floor - 1e-3)
    ]

    t = numbers
    expect: list[list[Any]] = []

    def face_checks(levels, top, span, y, boxes):
        return [
            ["depth", {"z_min": _r(levels[-1])}],
            ["rapids_clear", {"z_top": top}],
            ["air_feed", {"z_top": top}],
            *[
                [
                    "face_passes",
                    {
                        "z": _r(z),
                        "y": [y, 0.0],
                        "max_engagement": woc,
                        "radius": em_r,
                        "span": span,
                        "corner": corner,
                        "overhang": FACE_OVERHANG_MM,
                    },
                ]
                for z in levels
            ],
            ["keep_out", {"radius": em_r, "boxes": boxes}],
        ]

    def hole_checks(centres, top, bottom, radius, boxes):
        return [
            ["holes", {"centres": centres, "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": top, "open_holes": centres}],
            ["vertical_below_top", {"z_top": top}],
            ["air_feed", {"z_top": top}],
            ["keep_out", {"radius": radius, "boxes": boxes}],
        ]

    def chamfer_checks(top, boxes):
        return [
            ["rapids_clear", {"z_top": top}],
            ["air_feed", {"z_top": top}],
            ["keep_out", {"radius": chamfer_tool["dia"] / 2, "boxes": boxes}],
        ]

    programs = {
        "ms-stop-block-01-back": (
            back_skim,
            [t["em-half"]],
            0.0,
            [face_checks([0.0], back_skim, bar_x, -bar_y, jaws_back)],
        ),
        "ms-stop-block-02-edge": (
            edge_skim,
            [t["em-half"]],
            0.0,
            [face_checks([0.0], edge_skim, bar_x, -mating_top, jaws_edge)],
        ),
        "ms-stop-block-03-mating": (
            mating_top,
            [t["em-half"]],
            aim,
            [face_checks(mating_levels, mating_top, bar_x, -height_top, jaws_mating)],
        ),
        "ms-stop-block-04-height": (
            height_top,
            [t["em-half"]],
            height,
            [face_checks(height_levels, height_top, bar_x, -depth, jaws_height)],
        ),
        "ms-stop-block-05-end-skim": (
            bar_x,
            [t["em-half"]],
            bar_after_skim,
            [face_checks([bar_after_skim], bar_x, height, -depth, jaws_end_skim)],
        ),
        "ms-stop-block-06-rebate": (
            0.0,
            [t["em-eighth"]],
            -slot_depth,
            [
                [
                    ["rapids_clear", {"z_top": 0.0}],
                    ["air_feed", {"z_top": 0.0}],
                    [
                        "cleared",
                        {"points": rebate_points, "radius": e8_r, "z": _r(-slot_depth)},
                    ],
                    [
                        "keep_out",
                        {
                            "radius": e8_r,
                            "boxes": [
                                *rebate_jaws,
                                roof,
                                floor_box,
                                *tabs,
                                rebate_back,
                            ],
                        },
                    ],
                ],
            ],
        ),
        "ms-stop-block-07-locating-end": (
            bar_after_skim,
            [t["em-half"], t["chamfer"]],
            locating_tip,
            [
                face_checks(locating_levels, bar_after_skim, height, -depth, jaws_upright),
                chamfer_checks(far_top, jaws_upright),
            ],
        ),
        "ms-stop-block-08-far-end": (
            far_top,
            [t["em-half"]],
            length,
            [face_checks(far_levels, far_top, height, -depth, jaws_far)],
        ),
        "ms-stop-block-09-far-chamfer": (
            height,
            [t["chamfer"]],
            far_tip,
            [chamfer_checks(height, jaws_far_chamfer)],
        ),
        "ms-stop-block-10-thumb": (
            height,
            [t["spot"], t["drill-43"]],
            thumb_tip,
            [
                hole_checks(
                    [list(thumb_xy)],
                    height,
                    height - spot,
                    CENTRE_DRILL["body_mm"] / 2,
                    jaws_thumb,
                ),
                hole_checks([list(thumb_xy)], height, thumb_tip, d43 / 2, jaws_thumb),
            ],
        ),
    }
    for name, (top, tools, deepest, sections) in programs.items():
        expect += [
            [name, "tool_changes", {"z_top": top, "tools": tools, "loads_first": True}],
            [name, "spindle", {"rpm": [[2800.0]] * len(tools)}],
            [name, "pauses", {"z_top": top, "count": 0}],
            [name, "depth", {"z_min": _r(deepest)}],
        ]
        if len(sections) == 1:
            expect += [
                [name, check, kwargs]
                for check, kwargs in sections[0]
                if check != "depth"
            ]
        else:
            for k, checks in enumerate(sections):
                expect += [[f"{name}@{k}", check, kwargs] for check, kwargs in checks]
    for name, key, top in (
        ("ms-stop-block-11-thumb-tap", "tap_thumb", height),
        ("ms-stop-block-12-plate-tap-1", "tap_plate_1", 0.0),
        ("ms-stop-block-13-plate-tap-2", "tap_plate_2", 0.0),
    ):
        expect += [
            [
                name,
                "tap_stop",
                {
                    "tool": t["tap-guide"],
                    "at": manual[key]["at"],
                    "machine_top": MACHINE_Z_TOP_MM,
                },
            ],
            [name, "air_feed", {"z_top": top}],
        ]
    speeds = {face_rpm, rebate_rpm, chamfer_rpm, spot_rpm, d43_rpm}
    if speeds != {2800.0}:
        raise ValueError(
            f"every setting runs at 2800 rpm in the programs' checks, not {sorted(speeds)}"
        )

    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        # _stop_rod's box adds stop_clear_min_mm over the rod's top; the
        # fixtures check takes the real rod, with the shop's own floor.
        overrides={
            name: {"z_shifts": {"work stop rod": -p["stop_clear_min_mm"]}}
            for name in (
                "ms-stop-block-05-end-skim",
                "ms-stop-block-06-rebate",
                "ms-stop-block-07-locating-end",
                "ms-stop-block-08-far-end",
            )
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
            doc, f"Block {key}", ctx["step"], frame["origin"], frame["axes"]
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
# never fails the task. "gate" would fail it on a difference over the noise
# line or a rapid that cuts.
AS_MACHINED_MODE = "report"


def as_machined(ctx: dict[str, Any], inputs: Any) -> dict[str, Any]:
    """What the as-machined report needs: the sawn slice of the 3/4 × 1-1/4
    bar, ms-stop-block-01-back's stock in the ``back`` frame (the bar's width along X, its
    thickness along Y), the slice's thickness along Z at the plan's band
    (``blank_z_min_mm``..``blank_z_max_mm``), nominal its middle (the .59 the
    saw is marked at). ms-stop-block-01-back's Z0 is the sawn top less the skim, so the top
    stays put and the slice's length shows at the mating face. ms-stop-block-03-mating faces the
    mating face to ``thickness_aim_mm`` from the back face, not to the
    model's depth, and ms-stop-block-06-rebate (Z0) and ms-stop-block-10-thumb (Y0, the fixed jaw) are set on that
    faced mating face: their frames here stand on it, the ``rebate`` and
    ``thumb`` frames moved along model Z. The tap files (ms-stop-block-11-thumb-tap to ms-stop-block-13-plate-tap-2) are a tap
    guide by hand and cut nothing; the plate holes' #50 pilots are drilled
    from MHA-MS-03's ms-stop-plate-01-pair-pilot, not here."""
    p = inputs.plan["parameters"]
    (x0, x1), (y0, y1), (_z0, z1) = next(job["stock"] for job in ctx["jobs"] if job["frame"] == "back")
    lo, hi = p["blank_z_min_mm"], p["blank_z_max_mm"]
    nominal = (lo + hi) / 2
    mating = ctx["frames"]["mating"]["origin"][2] - p["thickness_aim_mm"]
    frames = {}
    for key in ("rebate", "thumb"):
        origin = ctx["frames"][key]["origin"]
        frames[f"{key}_faced"] = {
            "origin": [origin[0], origin[1], origin[2] + mating],
            "axes": ctx["frames"][key]["axes"],
        }
    frame_of = {op[0]: job["frame"] for job in ctx["jobs"] for op in job["ops"]}
    route = []
    for name, keys in PROGRAMS:
        found = {frame_of[k] for item in keys for k in ((item,) if isinstance(item, str) else item) if k in frame_of}
        key = found.pop() if found else None
        route.append([name, f"{key}_faced" if f"{key}_faced" in frames else key])
    f = inputs.features["features"]

    def plane(name: str) -> float:
        return f[name]["plane"]["value"]

    length, height, depth = plane("far_end"), plane("top_face"), plane("back_face")
    floor = plane("rebate_floor")
    shift = p["thickness_aim_mm"] - depth  # ms-stop-block-03-mating's aim past the model's depth
    thickness_aim = {
        "band_mm": [p["thickness_min_mm"], p["thickness_max_mm"]],
        "cad_mm": depth,
        "aim_mm": p["thickness_aim_mm"],
    }
    plugs = [f[name] for name in ("plate_tap_1", "plate_tap_2")]
    plug_r = max(h["dia"][1] for h in plugs) / 2
    plug_bottom = max(h["drill_depth"][1] for h in plugs) + _point(2 * plug_r)
    thumb = f["thumb_tap"]
    thumb_r = thumb["dia"][1] / 2
    expected = [
        {
            "name": "mating face thickness aim",
            "kind": "left",
            "within": [[0.0, length], [0.0, height], [-shift, 0.0]],
            "reason": "ms-stop-block-03-mating faces to thickness_aim_mm, the middle of the window's band; the model sits at its .480 REF floor (owner ruling 2026-11-21)",
            "aim": thickness_aim,
        },
        {
            "name": "thumb hole from the faced mating face",
            "kind": "left",
            "within": [
                [thumb["at"][0] - thumb_r, thumb["at"][0] + thumb_r],
                [0.0, floor],
                [thumb["at"][2] - thumb_r - shift, thumb["at"][2] + thumb_r + shift],
            ],
            "reason": "ms-stop-block-10-thumb sets Y0 on the mating face ms-stop-block-03-mating faced to its aim, so the hole stands its printed .170 from that face, the aim's shift off the model's",
            "aim": thickness_aim,
        },
        {
            "name": "plate pilots plugged",
            "kind": "left",
            "within": [[0.0, length], [0.0, floor], [-shift, plug_bottom]],
            "reason": "the two #2-56 holes are drilled #50 from MHA-MS-03's ms-stop-plate-01-pair-pilot and tapped by hand (Setup 14); the plugs touch the mating-face aim strip, so the box is that strip's below the rebate",
            "max_mm": plug_r,
        },
        {
            "name": "rebate height aim",
            "kind": "gouge",
            "within": [[0.0, length], [0.0, floor], [0.0, plane("rebate_back")]],
            "reason": "ms-stop-block-06-rebate aims the rebate height at its band's middle (rebate_height_aim_mm); the model sits at the sliding fit's minimum (SEE NOTE 1). The thumb hole's near wall, shifted with the faced mating face, joins the floor's strip, so the box runs down to the locating edge",
            "aim": {
                "band_mm": f["rebate_floor"]["rebate_height"],
                # The model's rebate height (ceiling − floor, 3.4035999 in
                # floats), as the export states it.
                "cad_mm": f["rebate_floor"]["rebate_height_nominal"],
                "aim_mm": p["rebate_height_aim_mm"],
            },
        },
    ]
    return {
        "parts": {
            "": {
                "blank": {
                    "frame": "back",
                    "box": [[x0, x1], [y0, y1], [z1 - nominal, z1]],
                    "length": {"axis": "z", "keep": "max", "mm": {"nominal": nominal, "min": lo, "max": hi}},
                },
                "route": route,
                "expected": expected,
            }
        },
        "frames": frames,
        "skip": {},
        "notes": ["the plate holes' pilots come from MHA-MS-03's ms-stop-plate-01-pair-pilot; every thread is tapped by hand"],
    }

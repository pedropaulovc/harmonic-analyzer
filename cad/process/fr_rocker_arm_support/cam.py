"""FreeCAD CAM recipe for MHA-FR-05, the rocker arm support.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The support's sizes
come from the feature export (the end faces, the foot and the top face, the
slant planes, the web faces, the pocket and cavity rectangles and their corner
radii, the foot holes and the chamfer's leg band); the blank, levels,
stepovers, allowances, holes' depths and the holding from ``plan.toml``
``[parameters]`` and ``milling_cuts``; cutter diameters, speeds and feeds
from the shop (``shop/``) and the plan's authored drill settings. Every path
is written here (``rt.custom``). Typed here, because no record carries them:
the #2 centre drill's catalogue geometry (it sets the spot depth), the twist
drills' 118° point, the approach, safe and clearance heights, the sampling
steps of the paths and the keep-out sizes of the clamps (a strap's lane, a
flange nut's reach).

Route (plan text in ``plan.toml``): one 3 x 8 x 8 in 1018 slab, the part's
X (7.56) along the sawn 8 in length, Y (7.00, the foot at -Y) along the
bar's 8 in width, Z (2.50) across the 3 in thickness, centred in it. First,
the whole slab standing on the table on its far bar edge, the FOOT edge up:
file 01 spots and drills the four foot holes down through the margin and
the foot into what the pockets will clear. Then on the table on four 1-2-3
blocks lying flat under its corners, under two step clamps, side A (+Z) up:
file 02 spots and drills two 13/32 stud holes through the slab inside the
cavity, on a line ``stud_y_mm`` behind the slab's middle, over the
middle T-slot, and counterbores them in the boss (waste) for the flange
nuts. Studs up through them hold the slab by the uncut boss, nuts and stud
ends below the top; the clamps come off.

The mill's spindle reaches the table only from 10.92 mm (.43 in) to 190.92 mm
behind its front edge (cnc.toml cnc.pm-30mv, #4225/#4238), less than the slab
is wide, and
the column's bellows bracket stands 177.8 mm behind the spindle just above
the table, so whatever is on the table stays within 167.8 mm behind the
spindle's front-most position. So each side is cut in two clampings, each
cutting the back of the slab, its front overhanging the table's front
edge: the FOOT toward you, the studs in the middle T-slot (the top half:
everything at or behind the joint line, Y ``joint_y_mm``), then the part
turned end for end about the vertical, the same holes now over the front
T-slot (the foot half: everything in front of it), its ``G54`` re-picked
on features the first clamping cut (side A's stud counterbores, side B's
stud holes) and the first clamping's end face trammed. The finish passes
meet at the joint on the end faces, the pocket's X walls, the end rims'
slant passes and the chamfers; the rough levels and the floor split at
their stations, the top half's rough running past the joint so both
halves' finish passes start and end there in cleared waste. Side A: 03
(rough levels, the pocket floor, the slant face), 04 (the pocket walls),
05 (the outline to just past the mid-plane, then the chamfer mill on the
slant face's edges and the pocket rim), turned: 06-08 the same for the
foot half, 08 also grooving the cavity rim in the web. Flipped end over
end onto the same studs (nuts on the boss's side B face), the boss on two
blocks and seven jacks under side A's slant face just inside the outline:
09-11 and, turned, 12-14 mill side B the same way (no groove), the outline
meeting side A's past the mid-plane. File 15 slots the cavity round the
boss from side B down into side A's groove, stopping above the web's A
face and leaving four tabs, so the boss's studs still hold the frame; then
the chamfer mill cuts side B's cavity rim. The bench saws the tabs.

Work frames (G54):
- File 01: X0 the centre between the sawn ends, Y0 the centre between the
  slab's faces (Y is model Z), Z0 the FOOT bar edge (Z is model -Y), the
  foot face half the bar's width less the part's half height below it.
- Files 02-15: X0 Y0 the part's centre (02-05 between the sawn ends and
  ``stud_y_mm`` in front of the middle T-slot's centre line, the stud
  holes' line; 06-15 on the datum hole the stud holes' file drilled),
  Z0 the slab's mid-plane (the top less half the miked thickness). 02-05
  are the model frame (side A up, the FOOT toward you); 06-08 the slab
  turned end for end about Z (X model -X, Y model -Y); 09-11 turned end
  over end about Y (X model -X, Z model -Z); 12-15 both (Y model -Y, Z
  model -Z). The part is symmetric in X and in Z, so one side's geometry
  serves both, and the cavity's rectangle and its pinwheel of tabs serve
  every frame.

Toolpath rules (owner rulings 2026-11-16): faces and rough levels zigzag
(ball screws), real G0 only above the stock, plunges beside the stock or
into waste a level deep at the plunge feed; the outline, the pocket walls
and the cavity climb.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "fr_rocker_arm_support"
COMMENT = "MHA-FR-05 rocker arm support"
# Programs in order, each listing its operation keys. A program whose keys
# are grouped in tuples is one section per group (a FreeCAD Job), joined at
# M6 tool changes; sections of one tool at one speed run on without a stop.
# Each half of each side runs as three files, so each climb loop is a tool
# section of its own that check_outline reads whole: the rough levels, the
# floor and the slant face; the pocket walls; the outline, then the
# chamfers. Keys: side (a, b), then 1 for the top half (the FOOT toward
# you), 2 for the foot half (turned end for end).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("fr-rocker-arm-support-01-foot", (("foot_spot",), ("foot_drill",))),
    (
        "fr-rocker-arm-support-02-studs",
        (("stud_spot",), ("stud_drill",), ("stud_cbore",)),
    ),
    ("fr-rocker-arm-support-03-a-top-mill", (("a1_rough",), ("a1_floor",), ("a1_slant",))),
    ("fr-rocker-arm-support-04-a-top-walls", (("a1_walls",),)),
    ("fr-rocker-arm-support-05-a-top-outline", (("a1_outline",), ("a1_chamfer",))),
    ("fr-rocker-arm-support-06-a-foot-mill", (("a2_rough",), ("a2_floor",), ("a2_slant",))),
    ("fr-rocker-arm-support-07-a-foot-walls", (("a2_walls",),)),
    ("fr-rocker-arm-support-08-a-foot-outline", (("a2_outline",), ("a2_chamfer",))),
    ("fr-rocker-arm-support-09-b-top-mill", (("b1_rough",), ("b1_floor",), ("b1_slant",))),
    ("fr-rocker-arm-support-10-b-top-walls", (("b1_walls",),)),
    ("fr-rocker-arm-support-11-b-top-outline", (("b1_outline",), ("b1_chamfer",))),
    ("fr-rocker-arm-support-12-b-foot-mill", (("b2_rough",), ("b2_floor",), ("b2_slant",))),
    ("fr-rocker-arm-support-13-b-foot-walls", (("b2_walls",),)),
    ("fr-rocker-arm-support-14-b-foot-outline", (("b2_outline",), ("b2_chamfer",))),
    ("fr-rocker-arm-support-15-cavity", (("cavity",), ("b_cavity_chamfer",))),
)
# The clampings (cam_nc.travel_findings): each placement of the part on the
# table, the programs it runs. The halves' turned clampings re-pick G54.
CLAMPINGS = (
    ("slab on its bar edge (Setup 2)", "edge", ("fr-rocker-arm-support-01-foot",)),
    ("side A, top half", "a1", ("fr-rocker-arm-support-02-studs", "fr-rocker-arm-support-03-a-top-mill",
                                "fr-rocker-arm-support-04-a-top-walls", "fr-rocker-arm-support-05-a-top-outline")),
    ("side A, foot half (turned)", "a2", ("fr-rocker-arm-support-06-a-foot-mill", "fr-rocker-arm-support-07-a-foot-walls",
                                          "fr-rocker-arm-support-08-a-foot-outline")),
    ("side B, top half", "b1", ("fr-rocker-arm-support-09-b-top-mill", "fr-rocker-arm-support-10-b-top-walls",
                                "fr-rocker-arm-support-11-b-top-outline")),
    ("side B, foot half (turned)", "b2", ("fr-rocker-arm-support-12-b-foot-mill", "fr-rocker-arm-support-13-b-foot-walls",
                                          "fr-rocker-arm-support-14-b-foot-outline", "fr-rocker-arm-support-15-cavity")),
)
# Every program loads its first tool (M6, the tool setter): each runs after a
# new clamping on whatever the mill last held.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task on a vise setup whose parallels break it.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's
# tool list among these.
CAM_TOOLS = ("em-3-8", "spot", "drill-13-32", "drill-5-16", "chamfer")
IN = 25.4
# A probe touch's reach (the standing page's Zeroing row): the ball's centre
# starts .20-.25 off the face, so it stands at most .25 plus the probe's
# radius .0571 (cnc.touch-probe effective tip 2.903 mm) off it.
PROBE_OFF_MM = 0.25 * IN + 2.903 / 2
# The plan's touches on the sawn ends and the jacks' check touches stand
# 1/4 in in from the far bar edge.
EDGE_IN_MM = 0.25 * IN
# ANSI #2 combined drill and countersink, 60° included: the shop record names
# the tool, not its geometry.
CENTRE_DRILL = {
    "body_mm": 3 / 16 * IN,
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "point_deg": 60.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# Passes start and finish this far clear of the stock's or the part's edge.
APPROACH_MM = 2.54
# Plunges and drill R planes start this far above the stock top.
SAFE_MM = 1.0
# Rapids between cuts run this far above the stock top: over the studs'
# flange nuts and the studs' ends (the plan's holding keeps each stud's end
# at most stud_above_seat_mm above its nut's seat).
CLEAR_MM = 50.8
# File 01's rapids run this far above the FOOT edge: the spindle is near the
# top of its travel; the step clamps on the edge stand beyond the holes'
# reach (keep-out boxes, FOOT_STUD_TOP_MM).
FOOT_CLEAR_MM = 12.7
# File 01's clamp studs (two kit studs joined by a coupling nut) stand at
# most 10-1/2 in over the table (Setup 2's holding).
FOOT_STUD_TOP_MM = 266.7
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Path sampling: the passes are computed at this spacing, every sample a
# path node (_nodes).
SAMPLE_MM = 0.5
# The rough passes along the walls stand this far off their allowance.
WALL_GAP_MM = 0.01
# How far past its allowance the rough may leave stock on a wall (the gap, the
# corners' chords and the posted digits).
STOCK_TOL_MM = 0.05
# Cutter-footprint sampling: its rim every RIM_STEP_DEG, an interior grid at
# DISC_GRID_MM, and CHORD_POINTS along each chord the footprint cuts on the
# rim's lower edges (the foot edge, the pocket's +Y wall): the slant falls
# along +Y, so its highest point under the cutter lies on the rim's lowest
# edge inside the footprint, exactly.
RIM_STEP_DEG = 0.5
DISC_GRID_MM = 1.0
CHORD_POINTS = 17
# Keep-outs typed here (no record gives them): a step clamp's lane, half its
# width either side of its centre line, its nose this far past the clamp
# point; a 3/8-16 flange nut's reach about its stud; a strap's height over
# what it clamps.
STRAP_HALF_WIDTH_MM = 12.7
STRAP_NOSE_MM = 12.7
NUT_RADIUS_MM = 12.7
# The spindle nose over the studs: wherever a nose of the plan's
# spindle_nose_dia_max_mm comes over a stud's flange nut, its face (the
# tool's tip plus its holder's gauge and projection) stays at least
# NOSE_CLEAR_MM above the stud's highest allowed end.
NOSE_CLEAR_MM = 5.0
# A tool in the R8 collet keeps at least this many of its diameters of shank
# in the collet (the 3/8 end mill 4, the 1/4 chamfer mill 2.8 at the plan's
# projections).
COLLET_GRIP_MIN_DIA = 2.5
STRAP_HEIGHT_MM = 25.4
# Path tolerances: an outline's cutter centre may stray this far from its
# offset (3 places, arc end-point rounding); a plan number the recipe
# recomputes must agree to this.
OUTLINE_TOL_MM = 0.01
PLAN_TOL_MM = 0.01
# The shop's rigidity screen (cad/docs/traveler-guidelines.md, rule T9): no
# cut more than about 1 in past a support, no span over about 4 in between
# two. Setups 5 and 6's jacks are checked against both over the whole slab.
OVERHANG_MAX_MM = 25.4
SPAN_MAX_MM = 101.6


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
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _setting(
    plan: dict[str, Any], shop: dict[str, Any], cut: str
) -> tuple[float, float]:
    """(rpm, mm/min) of the operation holding ``cut``: the shop setting it
    names, or, with no setting, the rpm and feed the cut itself authors."""
    op, record_cut = _op_with_cut(plan, cut)
    if "settings" not in op:
        return _cut(plan, cut, "rpm"), _cut(plan, cut, "feed_mm_min")
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    feed = record["chip_load_mm_per_tooth"] * record["flutes"] * rpm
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


def _segment_distance(a, b, p) -> float:
    """Distance in XY from point ``p`` to the segment ``a``–``b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = (
        0.0
        if length2 == 0
        else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    )
    return math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1])


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth at which the #2 centre drill's 60° countersink reaches ``dia``."""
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
    d = [p[i] - frame["origin"][i] for i in range(3)]
    return [sum(axis[i] * d[i] for i in range(3)) for axis in frame["axes"]]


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
    xy: tuple[float, float], top: float, tip: float, peck: float | None, clear: float
) -> list[str]:
    """Drill from ``top`` to ``tip`` in pecks of ``peck`` (``None``: one
    plunge), each with a full retract to the R plane."""
    clear, r_plane = _r(clear), _r(top + SAFE_MM)
    depths = []
    depth = top
    while peck is not None and depth - peck > tip + 1e-6:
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
    """The support's sizes from the feature export, model frame (mm). The
    route rests on the part's symmetry in X and Z and on rounded rectangles
    centred on the origin: each is checked."""
    f = features["features"]

    def plane(name: str, axis: str) -> float:
        p = f[name]["plane"]
        if p["axis"] != axis:
            raise ValueError(f"{name}: plane on {p['axis']}, expected {axis}")
        return float(p["value"])

    xe, xw = plane("east_end", "x"), plane("west_end", "x")
    yt, yf = plane("top_face", "y"), plane("foot", "y")
    web, web_m = plane("web_plus_z", "z"), plane("web_minus_z", "z")
    for what, a, b in (
        ("ends", xe, -xw),
        ("top and foot", yt, -yf),
        ("web faces", web, -web_m),
    ):
        if not math.isclose(a, b, abs_tol=1e-6):
            raise ValueError(
                f"the {what} are not symmetric about the origin: {a} / {-b}"
            )
    slant, slant_m = f["slant_plus_z"], f["slant_minus_z"]
    at, n = slant["at"], slant["normal"]
    if not (
        math.isclose(at[1], yf, abs_tol=1e-6) and n[0] == 0.0 and n[2] > 0 and n[1] > 0
    ):
        raise ValueError(
            "slant_plus_z: expected the foot edge's point and a normal in +Y+Z"
        )
    if not (
        math.isclose(slant_m["at"][2], -at[2], abs_tol=1e-6)
        and math.isclose(slant_m["normal"][1], n[1], abs_tol=1e-9)
        and math.isclose(slant_m["normal"][2], -n[2], abs_tol=1e-9)
    ):
        raise ValueError("slant_minus_z is not slant_plus_z mirrored in Z")
    zf, k = float(at[2]), n[1] / n[2]
    zt = zf - k * (yt - yf)
    if not math.isclose(zt, slant["top_half_width_nominal"], abs_tol=1e-3):
        raise ValueError(
            f"the slant reaches {zt:.4f} at the top, the export {slant['top_half_width_nominal']}"
        )

    def rrect(name: str) -> tuple[float, float, float]:
        rec = f[name]
        hx, hy = rec["length_nominal"] / 2, rec["height_nominal"] / 2
        rad = rec["corner_radius_nominal"]
        x0 = rec["at"][0]
        y0 = rec["at"][1]
        centre_x = x0 + hx
        # The pocket's "at" is its -X -Y corner, the cavity's its -X +Y corner.
        centre_y = y0 + hy if y0 < 0 else y0 - hy
        if abs(centre_x) > 1e-6 or abs(centre_y) > 1e-6:
            raise ValueError(
                f"{name}: not centred on the origin ({centre_x}, {centre_y})"
            )
        return hx, hy, rad

    pocket_x, pocket_y, pocket_r = rrect("pockets")
    cavity_x, cavity_y, cavity_r = rrect("cavity")
    if not math.isclose(f["pockets"]["at"][2], web, abs_tol=1e-6):
        raise ValueError("the pockets' floor is not the web face")
    holes = []
    for tag in ("a1", "a2", "a3", "a4"):
        h = f[f"foot_hole_{tag}"]
        if h["axis"] != [0.0, 1.0, 0.0] or not math.isclose(
            h["at"][1], yf, abs_tol=1e-6
        ):
            raise ValueError(f"foot_hole_{tag}: expected +Y from the foot face")
        holes.append(
            (float(h["at"][0]), float(h["at"][2]), float(h["nominal_dia"]), h["dia"])
        )
    chamfer = f["rim_chamfer"]
    return {
        "xe": xe,
        "yt": yt,
        "yf": yf,
        "web": web,
        "zf": zf,
        "zt": zt,
        "k": k,
        "pocket_x": pocket_x,
        "pocket_y": pocket_y,
        "pocket_r": pocket_r,
        "cavity_x": cavity_x,
        "cavity_y": cavity_y,
        "cavity_r": cavity_r,
        "holes": holes,
        "foot_thickness": -pocket_y - yf,
        "chamfer": float(chamfer["leg_nominal"]),
        "chamfer_band": [float(v) for v in chamfer["leg"]],
        "floor_corner_max": float(f["pockets"]["floor_corner_radius_max"]),
    }


# --- Heights and the cutter's footprint ----------------------------------------


def _rrect_inside(np, x, y, hx: float, hy: float, rad: float):
    """Inside the rectangle of half-sizes ``hx`` × ``hy`` with corners of
    radius ``rad``, centred on the origin."""
    ax = np.abs(x) - (hx - rad)
    ay = np.abs(y) - (hy - rad)
    box = (np.abs(x) <= hx) & (np.abs(y) <= hy)
    corner = (ax > 0) & (ay > 0)
    return box & (~corner | (ax * ax + ay * ay <= rad * rad))


def _disc(np, radius: float):
    """Offsets sampling a flat cutter's footprint: its rim every RIM_STEP_DEG
    and an interior grid at DISC_GRID_MM."""
    angles = np.radians(np.arange(0.0, 360.0, RIM_STEP_DEG))
    rim = np.stack([radius * np.cos(angles), radius * np.sin(angles)], axis=1)
    n = int(radius // DISC_GRID_MM)
    grid = np.arange(-n, n + 1) * DISC_GRID_MM
    gx, gy = np.meshgrid(grid, grid)
    inner = np.stack([gx.ravel(), gy.ravel()], axis=1)
    inner = inner[np.hypot(inner[:, 0], inner[:, 1]) < radius]
    return np.concatenate([rim, inner])


class _Field:
    """One side's finished (or allowance-grown) top surface, the side up, in
    the model frame: below the slant on the rim, the web (``floor``) in the
    pocket, ``bottom`` outside the outline; the boss (the uncut middle the
    studs clamp) is out of reach. ``wall`` grows the rim into the pocket and
    out past the outline, ``slant`` lifts the slant."""

    def __init__(
        self,
        np,
        g,
        *,
        wall: float,
        slant: float,
        floor: float,
        bottom: float,
        boss: float,
        radius: float,
    ):
        self.np, self.g = np, g
        self.wall, self.slant, self.floor, self.bottom, self.boss = (
            wall,
            slant,
            floor,
            bottom,
            boss,
        )
        self.radius = radius
        self.offsets = _disc(np, radius)
        # The rim's lower edges, just inside the rim.
        self.edges = (g["yf"] - wall + 1e-9, g["pocket_y"] - wall + 1e-9)

    def heights(self, x, y):
        np, g = self.np, self.g
        out = (np.abs(x) > g["xe"] + self.wall) | (np.abs(y) > g["yt"] + self.wall)
        pocket = _rrect_inside(
            np, x, y, g["pocket_x"] - self.wall, g["pocket_y"] - self.wall,
            g["pocket_r"] - self.wall,
        )
        rim = g["zf"] - g["k"] * (y - g["yf"]) + self.slant
        h = np.where(out, self.bottom, np.where(pocket, self.floor, rim))
        boss = (np.abs(x) <= self.boss) & (np.abs(y) <= self.boss)
        return np.where(boss, np.inf, h)

    def rim(self, x, y):
        """True where a point lies on the rim (the slant), allowance included."""
        np, g = self.np, self.g
        out = (np.abs(x) > g["xe"] + self.wall) | (np.abs(y) > g["yt"] + self.wall)
        pocket = _rrect_inside(
            np, x, y, g["pocket_x"] - self.wall, g["pocket_y"] - self.wall,
            g["pocket_r"] - self.wall,
        )
        return ~out & ~pocket

    def drop(self, points):
        """The lowest the cutter's tip may sit over each XY in ``points``
        (n × 2): the highest surface under its footprint."""
        np = self.np
        points = np.asarray(points, dtype=float)
        result = np.empty(len(points))
        chunk = max(1, 200_000 // len(self.offsets))
        t = np.linspace(-1.0, 1.0, CHORD_POINTS)
        for start in range(0, len(points), chunk):
            p = points[start : start + chunk]
            x = p[:, 0:1] + self.offsets[None, :, 0]
            y = p[:, 1:2] + self.offsets[None, :, 1]
            best = self.heights(x, y).max(axis=1)
            for edge in self.edges:
                dy = edge - p[:, 1]
                inside = np.abs(dy) < self.radius
                half = np.sqrt(np.clip(self.radius**2 - dy**2, 0.0, None)) * (1 - 1e-9)
                cx = p[:, 0:1] + half[:, None] * t[None, :]
                h = self.heights(cx, np.full_like(cx, edge)).max(axis=1)
                best = np.where(inside, np.maximum(best, h), best)
            result[start : start + chunk] = best
        return result

    def touches_rim(self, points):
        np = self.np
        points = np.asarray(points, dtype=float)
        result = np.empty(len(points), dtype=bool)
        chunk = max(1, 200_000 // len(self.offsets))
        for start in range(0, len(points), chunk):
            p = points[start : start + chunk]
            x = p[:, 0:1] + self.offsets[None, :, 0]
            y = p[:, 1:2] + self.offsets[None, :, 1]
            result[start : start + chunk] = self.rim(x, y).any(axis=1)
        return result


def _samples(a: float, b: float) -> list[float]:
    n = max(1, math.ceil(abs(b - a) / SAMPLE_MM - 1e-9))
    return [a + (b - a) * i / n for i in range(n + 1)]


def _wall_path(hx: float, hy: float, corner: float, near: float, s: int, toward: int):
    """Cutter centres along the three walls of a half (the ``s`` side in Y) of
    a ``hx`` × ``hy`` half-size rectangle with ``corner`` radii, from ``near`` on
    -X round to ``near`` on +X, and each one's unit vector to its wall
    (``toward`` 1: the walls lie outside the path)."""
    points, inward = [], []

    def run(a, b, normal):
        for t in _samples(0.0, math.dist(a, b)):
            f = t / math.dist(a, b)
            points.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
            inward.append((toward * normal[0], toward * normal[1]))

    run((-hx, near), (-hx, s * (hy - corner)), (-1.0, 0.0))
    for side in (-1, 1):
        if corner > 0:
            for arc in _samples(0.0, corner * math.pi / 2)[1:]:
                angle = arc / corner if side < 0 else math.pi / 2 - arc / corner
                normal = (side * math.cos(angle), s * math.sin(angle))
                points.append((side * (hx - corner) + corner * normal[0], s * (hy - corner) + corner * normal[1]))
                inward.append((toward * normal[0], toward * normal[1]))
        if side < 0:
            run((-hx + corner, s * hy), (hx - corner, s * hy), (0.0, s))
    run((hx, s * (hy - corner)), (hx, near), (1.0, 0.0))
    return points, inward


def _nodes(
    points: list[tuple[float, float]], zs: list[float], grade: float
) -> list[tuple[float, float, float]]:
    """Path nodes from samples at SAMPLE_MM, every sample a node. Between two
    samples whose heights differ by at most ``grade`` times their spacing
    (the slant's own fall, the steepest slope the field has off its walls)
    the cutter moves straight; across a wider step (a wall lies between
    them, anywhere in the interval) it climbs first (rising) or descends
    last (falling), so no move cuts below the field. Collinear nodes merge."""
    out: list[tuple[float, float, float]] = []

    def push(p):
        if out and all(abs(a - b) < 1e-9 for a, b in zip(out[-1], p)):
            return
        out.append(p)

    push((points[0][0], points[0][1], zs[0]))
    for i in range(len(points) - 1):
        (x0, y0), (x1, y1) = points[i], points[i + 1]
        z0, z1 = zs[i], zs[i + 1]
        if abs(z1 - z0) > grade * math.hypot(x1 - x0, y1 - y0) + 1e-6:
            top = max(z0, z1)
            push((x0, y0, top))
            push((x1, y1, top))
        push((x1, y1, z1))
    # Merge collinear runs.
    merged: list[tuple[float, float, float]] = []
    for p in out:
        if len(merged) >= 2:
            a, b = merged[-2], merged[-1]
            d1 = [b[i] - a[i] for i in range(3)]
            d2 = [p[i] - b[i] for i in range(3)]
            cross = [
                d1[1] * d2[2] - d1[2] * d2[1],
                d1[2] * d2[0] - d1[0] * d2[2],
                d1[0] * d2[1] - d1[1] * d2[0],
            ]
            dot = sum(d1[i] * d2[i] for i in range(3))
            if (
                math.hypot(*cross) < 1e-6 * max(1.0, math.hypot(*d1) * math.hypot(*d2))
                and dot > 0
            ):
                merged[-1] = p
                continue
        merged.append(p)
    return merged


def _moves(nodes, level_above: float) -> list[str]:
    """G1 lines through ``nodes`` (repeats as posted dropped): descents
    steeper than 45° that end below ``level_above`` (into stock a level deep)
    at the plunge feed, the rest at the feed."""
    lines = []
    prev = tuple(_r(v) for v in nodes[0])
    for node in nodes[1:]:
        p = tuple(_r(v) for v in node)
        if p == prev:
            continue
        drop = prev[2] - p[2]
        falling = (
            drop > 1e-6
            and p[2] < level_above - 1e-6
            and drop > math.dist(prev[:2], p[:2])
        )
        feed = "{plunge}" if falling else "{feed}"
        lines.append(f"G1 X{p[0]:.3f} Y{p[1]:.3f} Z{p[2]:.3f} F{feed}")
        prev = p
    return lines


def _enter(p, top: float, clear: float, level_above: float) -> list[str]:
    """Rapid over ``p`` at the clearance, down to just above the stock top,
    then feed down: to just above the last level through the cleared air, and
    at the plunge feed the last level deep."""
    above = min(top + SAFE_MM, max(level_above + SAFE_MM / 2, p[2]))
    lines = [
        f"G0 Z{_r(clear):.3f}",
        f"G0 X{_r(p[0]):.3f} Y{_r(p[1]):.3f}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
    ]
    if above < top + SAFE_MM - 1e-6:
        lines.append(f"G1 Z{_r(above):.3f} F{{feed}}")
    if p[2] < above - 1e-6:
        lines.append(f"G1 Z{_r(p[2]):.3f} F{{plunge}}")
    return lines


def _leave(top: float, clear: float) -> list[str]:
    return [f"G1 Z{_r(top + SAFE_MM):.3f} F{{feed}}", f"G0 Z{_r(clear):.3f}"]


def _raster(
    field: _Field,
    passes: list[tuple[str, Any, Any]],
    levels: list[float],
    first_above: float,
    top: float,
    clear: float,
    link_max: float,
    rim_only: bool = False,
    outside: tuple[float, float] | None = None,
) -> tuple[list[str], int]:
    """Passes, each ``(axis, station, (start, end))`` along ``axis``, at each
    of ``levels`` in turn (the first under ``first_above``): the cutter at the
    level or on the field, whichever is higher, only where the field is below
    the level above (there is stock to cut); ``rim_only`` keeps only where the
    cutter meets the rim. A pass ``("wall", points, inward)`` follows a wall:
    through ``points``, at a level only where the wall, along each point's
    unit vector in ``inward``, stands above it. Beside the X ends of a wall path
    at the half sizes ``outside``, the straight passes skip the strip that path
    clears at the same level. Each level's runs are taken nearest end first (a
    zigzag where the runs allow); a run links to the next at the level when
    the link is at most ``link_max`` long and stays on the field below the
    stock top, else the cutter leaves and re-enters from above. Returns the
    lines and the number of entries."""
    np = field.np
    lines: list[str] = []
    entries = 0
    sampled = []
    for axis, station, reach in passes:
        if axis == "wall":
            pts = station
            wall_top = field.drop(
                [(x + i * SAFE_MM, y + j * SAFE_MM) for (x, y), (i, j) in zip(pts, reach)]
            )
        else:
            pts = [(s, station) if axis == "x" else (station, s) for s in _samples(*reach)]
            wall_top = np.full(len(pts), np.inf)
        mask = field.touches_rim(pts) if rim_only else np.ones(len(pts), dtype=bool)
        skip = np.full(len(pts), -np.inf)
        if outside and axis == "x":
            beside = np.array([abs(x) >= outside[0] and abs(y) <= outside[1] for x, y in pts])
            if beside.any():
                skip[beside] = field.drop(
                    [(math.copysign(outside[0] - SAFE_MM, x), y) for (x, y), out in zip(pts, beside) if out]
                )
        sampled.append((pts, field.drop(pts), mask, wall_top, skip))
    previous = first_above
    for level in levels:
        runs = []
        for pts, drops, mask, wall_top, skip in sampled:
            cut = (drops < previous - 1e-6) & mask & (wall_top > level + 1e-6) & (skip <= level + 1e-6)
            i = 0
            while i < len(pts):
                if not cut[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < len(pts) and cut[j + 1]:
                    j += 1
                if j > i:
                    runs.append(
                        (
                            pts[i : j + 1],
                            [max(level, float(d)) for d in drops[i : j + 1]],
                        )
                    )
                i = j + 1
        position = None
        while runs:
            if position is None:
                index, reverse = 0, False
            else:
                index, reverse = min(
                    ((n, rev) for n in range(len(runs)) for rev in (False, True)),
                    key=lambda c: math.dist(
                        position[:2], runs[c[0]][0][-1 if c[1] else 0]
                    ),
                )
            pts, zs = runs.pop(index)
            if reverse:
                pts, zs = pts[::-1], zs[::-1]
            nodes = _nodes(pts, zs, field.g["k"])
            linked = False
            if (
                position is not None
                and math.dist(position[:2], nodes[0][:2]) <= link_max + 1e-6
            ):
                span = math.dist(position[:2], nodes[0][:2])
                lpts = (
                    [
                        (
                            position[0] + (nodes[0][0] - position[0]) * t / span,
                            position[1] + (nodes[0][1] - position[1]) * t / span,
                        )
                        for t in _samples(0.0, span)
                    ]
                    if span > 1e-9
                    else [tuple(position[:2])]
                )
                ld = field.drop(lpts)
                if np.all(np.isfinite(ld)) and float(ld.max()) < top - SAFE_MM:
                    lnodes = _nodes(
                        lpts, [max(level, float(d)) for d in ld], field.g["k"]
                    )
                    lines += _moves([position, *lnodes], previous)
                    position = lnodes[-1]
                    linked = True
            if not linked:
                if position is not None:
                    lines += _leave(top, clear)
                lines += _enter(nodes[0], top, clear, previous)
                entries += 1
                position = nodes[0]
            elif math.dist(position, nodes[0]) > 1e-6:
                lines += _moves([position, nodes[0]], previous)
            lines += _moves(nodes, previous)
            position = nodes[-1]
        if position is not None:
            lines += _leave(top, clear)
        previous = level
    return lines, entries


def _rrect_loop(hx: float, hy: float, rad: float, offset: float, outside: bool, clockwise: bool):
    """The cutter-centre loop at ``offset`` outside (``outside``) or inside a
    rounded rectangle of half-sizes ``hx`` × ``hy``, as elements (lines and
    arcs) and as G-code from its start, the middle of its -Y side. Also
    returns the part outline's elements in the same order and direction (for
    check_outline)."""
    d = offset if outside else -offset
    hx_c, hy_c = hx + d, hy + d
    rc = rad + d
    if rc <= 0:
        raise ValueError(f"offset {offset} leaves no corner arc in R{rad}")
    sx, sy = hx - rad, hy - rad  # corner centres at (±sx, ±sy)

    def seq_of(h: float, v: float) -> list[tuple]:
        # Anticlockwise sequence from the -Y side's middle.
        return [
            ("line", (0.0, -v), (sx, -v)),
            ("arc", (sx, -v), (h, -sy), (sx, -sy)),
            ("line", (h, -sy), (h, sy)),
            ("arc", (h, sy), (sx, v), (sx, sy)),
            ("line", (sx, v), (-sx, v)),
            ("arc", (-sx, v), (-h, sy), (-sx, sy)),
            ("line", (-h, sy), (-h, -sy)),
            ("arc", (-h, -sy), (-sx, -v), (-sx, -sy)),
            ("line", (-sx, -v), (0.0, -v)),
        ]

    seq, part_seq = seq_of(hx_c, hy_c), seq_of(hx, hy)
    if clockwise:
        seq = [(e[0], e[2], e[1], *e[3:]) for e in reversed(seq)]
        part_seq = [(e[0], e[2], e[1], *e[3:]) for e in reversed(part_seq)]
    return seq, part_seq


def _loop_gcode(seq, z: float, clockwise: bool) -> list[str]:
    lines = []
    for e in seq:
        end = e[2]
        if e[0] == "line":
            lines.append(
                f"G1 X{_r(end[0]):.3f} Y{_r(end[1]):.3f} Z{_r(z):.3f} F{{feed}}"
            )
        else:
            start, centre = e[1], e[3]
            word = "G2" if clockwise else "G3"
            lines.append(
                f"{word} X{_r(end[0]):.3f} Y{_r(end[1]):.3f} I{_r(centre[0] - start[0]):.3f} J{_r(centre[1] - start[1]):.3f} F{{feed}}"
            )
    return lines


def _elements(part_seq, tol: float) -> list[dict[str, Any]]:
    out = []
    for n, e in enumerate(part_seq):
        item = {
            "name": f"{e[0]} {n}",
            "start": [e[1][0], e[1][1]],
            "end": [e[2][0], e[2][1]],
            "tol": tol,
        }
        if e[0] == "arc":
            item["centre"] = [e[3][0], e[3][1]]
        out.append(item)
    # Drop zero-length lines (a corner-only side).
    return [e for e in out if "centre" in e or math.dist(e["start"], e["end"]) > 1e-9]


def _rect_half(xh: float, yh: float, offset: float, joint: float, foot: bool):
    """The rectangle's outside cutter path, clockwise (climb with M3), cut
    short at the joint line Y ``joint`` on the end faces (X ±``xh``): the
    foot half from the +X end at the joint down round the foot (-Y) and up
    the -X end to the joint, the top half from the -X end at the joint up
    round the top face and down the +X end; sharp corners rounded at the
    offset. Also the rectangle's elements in the same order."""
    o = offset
    if foot:
        seq = [
            ("line", (xh + o, joint), (xh + o, -yh)),
            ("arc", (xh + o, -yh), (xh, -yh - o), (xh, -yh)),
            ("line", (xh, -yh - o), (-xh, -yh - o)),
            ("arc", (-xh, -yh - o), (-xh - o, -yh), (-xh, -yh)),
            ("line", (-xh - o, -yh), (-xh - o, joint)),
        ]
        part = [
            {"name": "east end, from the joint", "start": [xh, joint], "end": [xh, -yh]},
            {"name": "foot", "start": [xh, -yh], "end": [-xh, -yh]},
            {"name": "west end, to the joint", "start": [-xh, -yh], "end": [-xh, joint]},
        ]
    else:
        seq = [
            ("line", (-xh - o, joint), (-xh - o, yh)),
            ("arc", (-xh - o, yh), (-xh, yh + o), (-xh, yh)),
            ("line", (-xh, yh + o), (xh, yh + o)),
            ("arc", (xh, yh + o), (xh + o, yh), (xh, yh)),
            ("line", (xh + o, yh), (xh + o, joint)),
        ]
        part = [
            {"name": "west end, from the joint", "start": [-xh, joint], "end": [-xh, yh]},
            {"name": "top face", "start": [-xh, yh], "end": [xh, yh]},
            {"name": "east end, to the joint", "start": [xh, yh], "end": [xh, joint]},
        ]
    for e in part:
        e["tol"] = OUTLINE_TOL_MM
    return seq, part


def _rrect_half(hx: float, hy: float, rad: float, offset: float, joint: float, foot: bool):
    """A rounded rectangle's inside cutter path, anticlockwise (climb with
    M3), cut short at the joint line Y ``joint`` on its X walls: the foot half
    from the -X wall at the joint down round the -Y side and up the +X wall,
    the top half from the +X wall up round the +Y side and down the -X wall.
    Also the rectangle's own elements in the same order and direction."""

    def seq_of(h: float, v: float) -> list[tuple]:
        sx, sy = hx - rad, hy - rad
        if foot:
            return [
                ("line", (-h, joint), (-h, -sy)),
                ("arc", (-h, -sy), (-sx, -v), (-sx, -sy)),
                ("line", (-sx, -v), (sx, -v)),
                ("arc", (sx, -v), (h, -sy), (sx, -sy)),
                ("line", (h, -sy), (h, joint)),
            ]
        return [
            ("line", (h, joint), (h, sy)),
            ("arc", (h, sy), (sx, v), (sx, sy)),
            ("line", (sx, v), (-sx, v)),
            ("arc", (-sx, v), (-h, sy), (-sx, sy)),
            ("line", (-h, sy), (-h, joint)),
        ]

    if rad - offset <= 0:
        raise ValueError(f"offset {offset} leaves no corner arc in R{rad}")
    if not abs(joint) < hy - rad:
        raise ValueError(f"the joint Y{joint:g} is not on the rectangle's straight X walls")
    return seq_of(hx - offset, hy - offset), seq_of(hx, hy)


def _clip_loop(nodes, joint: float, foot: bool) -> list[tuple[float, float, float]]:
    """The run of a closed loop of path nodes (first = last) at or in front
    of the joint line Y ``joint`` (``foot``) or at or behind it, in the
    loop's order, its two ends on the line (interpolated)."""

    def kept(y: float) -> bool:
        return y <= joint + 1e-9 if foot else y >= joint - 1e-9

    ring = [tuple(n) for n in nodes[:-1]]
    start = next(i for i, n in enumerate(ring) if not kept(n[1]))
    ring = ring[start:] + ring[:start] + [ring[start]]
    out: list[tuple[float, float, float]] = []
    for a, b in zip(ring, ring[1:]):
        if kept(a[1]) != kept(b[1]):
            t = (joint - a[1]) / (b[1] - a[1])
            cross = tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
            if not out or math.dist(out[-1], cross) > 1e-9:
                out.append(cross)
        if kept(b[1]) and (not out or math.dist(out[-1], b) > 1e-9):
            out.append(b)
    if sum(1 for a, b in zip(ring, ring[1:]) if kept(a[1]) != kept(b[1])) != 2:
        raise ValueError("the joint line does not cut the loop in two")
    return out


_TURNED_WORD = re.compile(r"\b([XYIJ])(-?\d+\.\d+)")


def _turn_lines(lines: list[str]) -> list[str]:
    """Model-frame lines as posted with the part turned end for end about the
    vertical: X, Y and the arcs' I, J change sign (a rotation: G2 and G3
    keep their turn, a climb stays a climb)."""
    return [
        _TURNED_WORD.sub(lambda m: f"{m.group(1)}{_r(-float(m.group(2))):.3f}", line)
        for line in lines
    ]


def _turn_xy(point) -> list[float]:
    return [_r(-point[0]), _r(-point[1])]


def _turn_elements(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {**e, **{k: [-e[k][0], -e[k][1]] for k in ("start", "end", "centre") if k in e}}
        for e in elements
    ]


def _y_extent(lines: list[str]) -> tuple[float, float]:
    """The lowest and highest Y the lines name."""
    ys = [float(m.group(1)) for line in lines for m in re.finditer(r"\bY(-?\d+\.\d+)", line)]
    return min(ys), max(ys)


def _chamfer_depth(c: float, g: float) -> tuple[float, float]:
    """For an edge where a vertical wall meets a face sloping g (rise per run)
    going from the edge into the material, the 45° cone's depth on the wall
    that gives equal mean legs ``c``: returns (wall leg, face leg)."""
    ratio = math.sqrt(1 + g * g) / (1 - g)
    wall = 2 * c / (1 + ratio)
    return wall, wall * ratio


def _chamfer_path(points, top_z, slope, c: float, e: float):
    """Apex nodes along an edge loop: ``points`` the edge's XY with the
    outward direction (into the cutter's side) at each, ``top_z`` the face
    height there, ``slope`` the face's rise into the material there. The
    apex sits ``e`` off the wall into the cutter's side, the wall leg plus
    ``e`` below the face's edge."""
    nodes = []
    for (x, y, nx, ny), z, g in zip(points, top_z, slope):
        wall, _face = _chamfer_depth(c, g)
        nodes.append((x + nx * e, y + ny * e, z - wall - e))
    return nodes


def _rrect_edge(hx: float, hy: float, rad: float, inward: bool, step: float):
    """Points along a rounded rectangle's edge every ``step``, anticlockwise
    from the -Y side's middle, each with the unit normal pointing away from
    the material: inward (into the rectangle) for a pocket or cavity rim."""
    sx, sy = hx - rad, hy - rad
    pts = []
    segments = [
        ("line", (0.0, -hy), (sx, -hy), (0, -1)),
        ("arc", (sx, -sy), -90.0, 0.0),
        ("line", (hx, -sy), (hx, sy), (1, 0)),
        ("arc", (sx, sy), 0.0, 90.0),
        ("line", (sx, hy), (-sx, hy), (0, 1)),
        ("arc", (-sx, sy), 90.0, 180.0),
        ("line", (-hx, sy), (-hx, -sy), (-1, 0)),
        ("arc", (-sx, -sy), 180.0, 270.0),
        ("line", (-sx, -hy), (0.0, -hy), (0, -1)),
    ]
    sign = -1.0 if inward else 1.0
    for seg in segments:
        if seg[0] == "line":
            (x0, y0), (x1, y1), (nx, ny) = seg[1], seg[2], seg[3]
            n = max(1, math.ceil(math.dist((x0, y0), (x1, y1)) / step))
            for i in range(n):
                t = i / n
                pts.append(
                    (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, sign * nx, sign * ny)
                )
        else:
            (cx, cy), a0, a1 = seg[1], seg[2], seg[3]
            n = max(1, math.ceil(math.radians(a1 - a0) * rad / step))
            for i in range(n):
                a = math.radians(a0 + (a1 - a0) * i / n)
                pts.append(
                    (
                        cx + rad * math.cos(a),
                        cy + rad * math.sin(a),
                        sign * math.cos(a),
                        sign * math.sin(a),
                    )
                )
    pts.append(pts[0])
    return pts


def _rect_edge(xh: float, yh: float, step: float, corner_steps: int = 18):
    """The outline's edge, anticlockwise from the foot's middle, every
    ``step``; at each sharp corner the normal swings round the corner point
    (the apex circles it)."""
    corners = [(xh, -yh), (xh, yh), (-xh, yh), (-xh, -yh)]
    pts = []
    sides = [
        ((0.0, -yh), (xh, -yh), (0, -1)),
        ((xh, -yh), (xh, yh), (1, 0)),
        ((xh, yh), (-xh, yh), (0, 1)),
        ((-xh, yh), (-xh, -yh), (-1, 0)),
        ((-xh, -yh), (0.0, -yh), (0, -1)),
    ]
    for index, ((x0, y0), (x1, y1), (nx, ny)) in enumerate(sides):
        n = max(1, math.ceil(math.dist((x0, y0), (x1, y1)) / step))
        for i in range(n):
            t = i / n
            pts.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, nx, ny))
        if index < 4:
            cx, cy = corners[index]
            a0 = math.atan2(ny, nx)
            for j in range(corner_steps + 1):
                a = a0 + math.pi / 2 * j / corner_steps
                pts.append((cx, cy, math.cos(a), math.sin(a)))
    pts.append(pts[0])
    return pts


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    import numpy as np

    g = _geometry(features)
    p = plan["parameters"]
    xe, yt, web, k = g["xe"], g["yt"], g["web"], g["k"]

    # The blank: the bar's thickness band (calipers), its width band and the
    # sawn length's band; the programs are posted for the largest.
    t_max = p["bar_thickness_max_mm"]
    top = t_max / 2
    _agree(plan, "stock_top_mm", top)
    xs = p["blank_length_max_mm"] / 2
    ys = p["bar_width_max_mm"] / 2
    if p["bar_thickness_min_mm"] / 2 <= g["zf"]:
        raise ValueError("the thinnest bar does not clean up the foot's slant edge")
    if p["blank_length_min_mm"] / 2 <= xe or p["bar_width_min_mm"] / 2 <= yt:
        raise ValueError("the smallest blank does not hold the part")

    em = _shop_tool(plan, shop, "em-3-8")
    d = em["diameter_mm"]
    r = d / 2
    _agree(plan, "em_dia_mm", d)
    loc = em["flute_length_mm"]
    rpm_em, feed_em = _setting(plan, shop, "rough levels")
    plunge_em = feed_em * p["plunge_feed_fraction"]
    _agree(plan, "em_plunge_feed_mm", plunge_em)
    for name in (
        "floor finish",
        "pocket walls",
        "outline finish",
        "slant finish",
        "cavity rough",
        "cavity finish",
    ):
        if _setting(plan, shop, name) != (rpm_em, feed_em):
            raise ValueError(f"'{name}' runs at another setting than 'rough levels'")
    a = p["finish_stock_mm"]
    boss = p["boss_half_mm"]
    bottom = -p["outline_past_mm"]
    step_r, level_max = p["rough_stepover_mm"], p["rough_level_max_mm"]
    step_s, step_f = p["slant_stepover_mm"], p["floor_stepover_mm"]
    for name, key, value in (
        ("rough levels", "radial_woc_mm", d),
        ("rough levels", "axial_doc_mm", level_max),
        ("floor finish", "radial_woc_mm", step_f),
        ("floor finish", "axial_doc_mm", a),
        ("pocket walls", "radial_woc_mm", a),
        ("outline finish", "radial_woc_mm", a),
        ("slant finish", "radial_woc_mm", step_s),
    ):
        if not math.isclose(_cut(plan, name, key), value, abs_tol=PLAN_TOL_MM):
            raise ValueError(f"'{name}' {key} is not {value:.4f}")
    # The deepest walls the end mill cuts in one pass: the outline from the
    # foot's slant edge to past the mid-plane, the pocket wall from the foot
    # rim to the web; both inside its flutes.
    outline_depth = g["zf"] - bottom
    wall_depth = g["zf"] - g["k"] * (-g["pocket_y"] - g["yf"]) - web
    _agree(plan, "outline_depth_mm", outline_depth)
    _agree(plan, "pocket_wall_depth_mm", wall_depth)
    for name, depth in (
        ("outline finish", outline_depth),
        ("pocket walls", wall_depth),
    ):
        if not math.isclose(
            _cut(plan, name, "axial_doc_mm"), depth, abs_tol=PLAN_TOL_MM
        ):
            raise ValueError(f"'{name}' axial_doc_mm is not {depth:.4f}")
    if top - bottom > loc:
        raise ValueError(
            f"the levels reach {top - bottom:.2f} below the top, past the flutes' {loc}"
        )
    # The boss: inside the cavity by the end mill's diameter and a margin,
    # so file 15's slot at the cavity wall never meets it; the studs' nuts on it.
    cav_x, cav_y = g["cavity_x"], g["cavity_y"]
    cav = min(cav_x, cav_y)
    if boss > cav - d - p["boss_margin_mm"] + 1e-9:
        raise ValueError(f"the boss {boss} reaches within the cavity slot's {cav - d}")
    stud_x = p["stud_x_mm"]
    if stud_x + NUT_RADIUS_MM > boss:
        raise ValueError("a stud's flange nut overhangs the boss")
    if p["floor_corner_max_mm"] != g["floor_corner_max"]:
        raise ValueError("process.floor_corner_max_mm is not the export's")

    clear = top + CLEAR_MM
    levels = _levels(top, bottom, level_max)
    _agree(plan, "rough_level_mm", top - levels[0])
    floor_rough = web + a

    # Rough raster along X (the slant is level along X), stations across Y in
    # equal steps from one bar edge to the other: the outermost passes'
    # centres on the widest bar's edges (half the cutter in the bar, inside
    # the slot the cut declares), so no pass stands farther behind the middle
    # than the bar's half width, which each clamping reaches at the back.
    def stations(lo: float, hi: float, step: float) -> list[float]:
        n = math.ceil((hi - lo) / step - 1e-9)
        return [lo + (hi - lo) * i / n for i in range(n + 1)]

    # The two halves of each side (the mill's Y reach and the column's
    # bellows bracket, #4225): each clamping cuts only the back of the slab.
    # The first (the FOOT toward you, the model frame) cuts the top half,
    # everything at or behind the joint line; the second (turned end for end
    # about the vertical, the foot at the back) the foot half, everything in
    # front of it.
    joint = p["joint_y_mm"]
    halves = ("top", "foot")
    turned = "foot"
    rough_ys = stations(-ys, ys, step_r)
    _agree(plan, "rough_station_mm", rough_ys[1] - rough_ys[0])
    # The top half roughs from the back edge forward to the first station at
    # or in front of the joint, so the waste the finish passes' cutters sweep
    # where they end on the joint (a cutter radius past it) is cleared in its
    # own clamping; the foot half takes the stations in front of that, from
    # the joint side outward, its first a stepover into stock.
    split = max(i for i, y in enumerate(rough_ys) if y <= joint)
    x_run = (-(xs + r + APPROACH_MM), xs + r + APPROACH_MM)
    rough_field = _Field(
        np, g, wall=a, slant=a, floor=floor_rough, bottom=bottom, boss=boss, radius=r
    )
    rough_link = 1.5 * (rough_ys[1] - rough_ys[0])
    rough: dict[str, list[str]] = {}
    rough_entries = 0
    for half, half_ys in (("top", rough_ys[split:][::-1]), ("foot", rough_ys[:split][::-1])):
        passes = [
            ("x", y, x_run if i % 2 == 0 else x_run[::-1]) for i, y in enumerate(half_ys)
        ]
        # The stations stop where the next would cut a wall, and the passes'
        # ends leave scallops on the walls they stop at. So each level also
        # runs along every wall at its allowance, and the finish passes meet
        # only the stock their cuts declare.
        s = 1 if half == "top" else -1
        near = rough_ys[split] if half == "top" else joint
        gap = WALL_GAP_MM
        margin = (xe + a + r + gap, yt + a + r + gap)
        if xs > margin[0] + r:
            raise ValueError("a pass beside the outline does not clear the bar's sawn end")
        for hx, hy, corner, toward in (
            (g["pocket_x"] - a - r - gap, g["pocket_y"] - a - r - gap, g["pocket_r"] - a - r - gap, 1),
            (*margin, 0.0, -1),
        ):
            passes.append(("wall", *_wall_path(hx, hy, corner, near, s, toward)))
        rough[half], entries = _raster(rough_field, passes, levels, top, top, clear, rough_link, outside=margin)
        rough_entries += entries

    # Floor finish: the web, the walls' allowance kept, passes along X, each
    # half its stations, the foot half's from the joint outward.
    # The passes stop short of the boss, whose sides the rough left stepped:
    # the ring they leave an allowance high lies inside the cavity slot (file
    # 15), which clears the boss by the boss margin.
    floor_field = _Field(
        np, g, wall=a, slant=a, floor=web, bottom=bottom,
        boss=boss + p["boss_margin_mm"] - 1.0, radius=r,
    )
    fy = g["pocket_y"] - a - r
    fx = g["pocket_x"] - a - r
    floor_ys = stations(-fy, fy, step_f)
    floor_link = 1.5 * (floor_ys[1] - floor_ys[0])
    floor_lines: dict[str, list[str]] = {}
    for half in halves:
        half_ys = [y for y in floor_ys if (y >= joint) == (half == "top")][:: 1 if half == "top" else -1]
        passes = [
            ("x", y, (-fx, fx) if i % 2 == 0 else (fx, -fx)) for i, y in enumerate(half_ys)
        ]
        floor_lines[half], _ = _raster(
            floor_field, passes, [web], floor_rough, top, clear, floor_link
        )

    def entered(seq, z: float, clockwise: bool, lead_in, lead_out) -> list[str]:
        """A finish path at ``z``, entered and left square to its wall from a
        lead an allowance off it in the cleared waste, plunging and lifting in
        air (at the plunge feed down)."""
        start = seq[0][1]
        return [
            f"G0 Z{_r(clear):.3f}",
            f"G0 X{_r(lead_in[0]):.3f} Y{_r(lead_in[1]):.3f}",
            f"G0 Z{_r(top + SAFE_MM):.3f}",
            f"G1 Z{_r(z):.3f} F{{plunge}}",
            f"G1 X{_r(start[0]):.3f} Y{_r(start[1]):.3f} F{{feed}}",
            *_loop_gcode(seq, z, clockwise=clockwise),
            f"G1 X{_r(lead_out[0]):.3f} Y{_r(lead_out[1]):.3f} F{{feed}}",
            f"G1 Z{_r(top + SAFE_MM):.3f} F{{feed}}",
            f"G0 Z{_r(clear):.3f}",
        ]

    # Pocket walls: each half's climb path (anticlockwise inside) at the web,
    # the whole wall in one pass, from the joint on one X wall round to the
    # joint on the other; the leads an allowance in from the wall, in the
    # ring the rough cleared. Outline: each half's climb path (clockwise
    # outside) at the outline's bottom, from the joint on one end face round
    # to the joint on the other; the leads an allowance out, in the margin
    # the rough cleared.
    walls: dict[str, list[str]] = {}
    wall_parts: dict[str, list[dict[str, Any]]] = {}
    wall_leads: dict[str, list[tuple[float, float]]] = {}
    outline: dict[str, list[str]] = {}
    out_parts: dict[str, list[dict[str, Any]]] = {}
    out_leads: dict[str, list[tuple[float, float]]] = {}
    for half in halves:
        seq, part_seq = _rrect_half(
            g["pocket_x"], g["pocket_y"], g["pocket_r"], r, joint, half == "foot"
        )
        wall_leads[half] = [
            (pt[0] - math.copysign(a, pt[0]), pt[1]) for pt in (seq[0][1], seq[-1][2])
        ]
        walls[half] = entered(seq, web, False, *wall_leads[half])
        wall_parts[half] = _elements(part_seq, OUTLINE_TOL_MM)
        seq, out_parts[half] = _rect_half(xe, yt, r, joint, half == "foot")
        out_leads[half] = [
            (pt[0] + math.copysign(a, pt[0]), pt[1]) for pt in (seq[0][1], seq[-1][2])
        ]
        outline[half] = entered(seq, bottom, True, *out_leads[half])

    # Slant finish: passes along Y (the slant falls along Y, so the cutter's
    # trailing edge sweeps it), stations along X; the walls already final.
    # Over the end rims each pass runs to the joint from its half's side;
    # beside the pocket, over the foot's and the top face's rims, each pass
    # lies wholly in one half.
    slant_field = _Field(
        np, g, wall=0.0, slant=0.0, floor=web, bottom=bottom, boss=boss, radius=r
    )
    slant_xs = stations(-xe, xe, step_s)
    _agree(plan, "slant_station_mm", slant_xs[1] - slant_xs[0])
    y_out = yt + r + APPROACH_MM
    inner_x = g["pocket_x"] - r
    inner_y = g["pocket_y"] - r
    if not abs(joint) < inner_y:
        raise ValueError("the joint does not cross the pocket's X walls")
    slant: dict[str, list[str]] = {}
    for half in halves:
        foot = half == "foot"
        passes = []
        for i, x in enumerate(slant_xs):
            if abs(x) >= inner_x:
                span = (-y_out, joint) if foot else (joint, y_out)
            else:
                span = (-y_out, -inner_y) if foot else (inner_y, y_out)
            passes.append(("y", x, span if i % 2 == 0 else span[::-1]))
        # Only where the cutter meets the rim, on the field itself: the walls
        # are final and the floor below, so a pass ends where it leaves the rim.
        slant[half], _ = _raster(
            slant_field, passes, [-math.inf], top, top, clear, 1.5 * step_s, rim_only=True
        )
    slant_low = min(
        float(m.group(1))
        for half in halves
        for line in slant[half]
        if (m := re.search(r" Z(-?[\d.]+) F", line))
    )
    if not g["zt"] - 1e-3 <= slant_low <= g["zt"] + 0.1:
        raise ValueError(
            f"the slant finish reaches Z{slant_low}, not the top edge's {g['zt']:.3f}"
        )

    # Chamfers (T5): apex nodes round the outline (clockwise), the pocket rim
    # and the cavity groove (anticlockwise); each loop entered from above in
    # the air beside its edge (the groove ramps in along its path).
    cm = _shop_tool(plan, shop, "chamfer")
    cm_r = cm["diameter_mm"] / 2
    e = p["chamfer_clear_mm"]
    c = g["chamfer"]
    band = g["chamfer_band"]
    legs = {}
    for name, slope in (("level", 0.0), ("foot", -k), ("top", k)):
        legs[name] = _chamfer_depth(c, slope)
        for leg in legs[name]:
            if not band[0] <= leg <= band[1]:
                raise ValueError(
                    f"the {name} edge's chamfer leg {leg:.3f} is outside {band}"
                )
    deepest_cone = max(w for w, _ in legs.values()) + e
    if deepest_cone > cm["flute_length_mm"]:
        raise ValueError("the chamfer cone runs past the mill's cutting length")
    _agree(plan, "chamfer_foot_wall_mm", legs["foot"][0])
    _agree(plan, "chamfer_top_wall_mm", legs["top"][0])

    def slant_z(y: float) -> float:
        return g["zf"] - k * (y - g["yf"])

    outer = _rect_edge(xe, yt, 1.0)[::-1]
    outer_nodes = _chamfer_path(
        outer, [slant_z(pt[1]) for pt in outer], [k * pt[3] for pt in outer], c, e
    )
    pocket_edge = _rrect_edge(
        g["pocket_x"], g["pocket_y"], g["pocket_r"], inward=True, step=1.0
    )
    # Into the material is against the normal (which points into the
    # pocket): the slope there is -k times the material direction's Y.
    pocket_nodes = _chamfer_path(
        pocket_edge,
        [slant_z(pt[1]) for pt in pocket_edge],
        [k * pt[3] for pt in pocket_edge],
        c,
        e,
    )
    cavity_edge = _rrect_edge(cav_x, cav_y, g["cavity_r"], inward=True, step=1.0)
    cavity_nodes = _chamfer_path(
        cavity_edge, [web] * len(cavity_edge), [0.0] * len(cavity_edge), c, e
    )

    def loop(nodes, ramp_mm: float = 0.0) -> list[str]:
        start = nodes[0]
        out = [
            f"G0 Z{_r(clear):.3f}",
            f"G0 X{_r(start[0]):.3f} Y{_r(start[1]):.3f}",
            f"G0 Z{_r(top + SAFE_MM):.3f}",
        ]
        if ramp_mm <= 0:
            out.append(f"G1 Z{_r(start[2]):.3f} F{{plunge}}")
            for n in nodes[1:]:
                out.append(
                    f"G1 X{_r(n[0]):.3f} Y{_r(n[1]):.3f} Z{_r(n[2]):.3f} F{{feed}}"
                )
        else:
            # Down to the web, then along the path sinking to depth over
            # ramp_mm; round once more past the ramp.
            surface = web
            out.append(f"G1 Z{_r(surface):.3f} F{{feed}}")
            run = 0.0
            prev = nodes[0]
            ramped = []
            for n in nodes[1:]:
                run += math.dist(prev[:2], n[:2])
                t = min(1.0, run / ramp_mm)
                ramped.append((n[0], n[1], surface + (n[2] - surface) * t))
                prev = n
            for n in ramped:
                out.append(
                    f"G1 X{_r(n[0]):.3f} Y{_r(n[1]):.3f} Z{_r(n[2]):.3f} F{{plunge}}"
                    if n[2] > nodes[0][2] + 1e-6
                    else f"G1 X{_r(n[0]):.3f} Y{_r(n[1]):.3f} Z{_r(n[2]):.3f} F{{feed}}"
                )
            run = 0.0
            prev = nodes[0]
            for n in nodes[1:]:
                out.append(
                    f"G1 X{_r(n[0]):.3f} Y{_r(n[1]):.3f} Z{_r(n[2]):.3f} F{{feed}}"
                )
                run += math.dist(prev[:2], n[:2])
                prev = n
                if run > ramp_mm + 1.0:
                    break
        out += [f"G1 Z{_r(top + SAFE_MM):.3f} F{{feed}}", f"G0 Z{_r(clear):.3f}"]
        return out

    # Each half chamfers the outline's and the pocket rim's edges on its side
    # of the joint, from the joint round to the joint. Side A's cavity rim: a
    # groove along the cavity line on the web, whole in the second (turned)
    # clamping (file 15's slot from side B stops above the web's A face and
    # meets it). Side B's: its real edge, cut in file 15 after the cavity
    # slot, the boss still standing on its tabs and studs.
    chamfers: dict[tuple[str, str], list[str]] = {}
    chamfer_low: dict[tuple[str, str], float] = {}
    for half in halves:
        runs = [_clip_loop(nodes, joint, half == "foot") for nodes in (outer_nodes, pocket_nodes)]
        edges = [line for run in runs for line in loop(run)]
        low = min(n[2] for run in runs for n in run)
        chamfers[("b", half)], chamfer_low[("b", half)] = edges, low
        if half != turned:
            chamfers[("a", half)], chamfer_low[("a", half)] = edges, low
        else:
            chamfers[("a", half)] = edges + loop(cavity_nodes, ramp_mm=p["groove_ramp_mm"])
            chamfer_low[("a", half)] = min(low, min(n[2] for n in cavity_nodes))
    # The second clamping's paths as posted with the part turned end for end.
    for paths in (rough, floor_lines, walls, outline, slant):
        paths[turned] = _turn_lines(paths[turned])
    for side in ("a", "b"):
        chamfers[(side, turned)] = _turn_lines(chamfers[(side, turned)])
    wall_parts[turned] = _turn_elements(wall_parts[turned])
    out_parts[turned] = _turn_elements(out_parts[turned])
    wall_leads[turned] = [_turn_xy(pt) for pt in wall_leads[turned]]
    out_leads[turned] = [_turn_xy(pt) for pt in out_leads[turned]]
    cavity_chamfer = loop(cavity_nodes)
    cavity_chamfer_low = min(n[2] for n in cavity_nodes)
    rpm_cm, feed_cm = _setting(plan, shop, "chamfers")
    plunge_cm = feed_cm * p["plunge_feed_fraction"]

    # --- File 02: stud holes ---------------------------------------------------
    d1332 = _shop_tool(plan, shop, "drill-13-32")["diameter_mm"]
    spot_dia = p["spot_dia_mm"]
    spot_z = top - _spot_depth(spot_dia)
    if spot_dia >= d1332:
        raise ValueError("the stud spot would chamfer its hole")
    # The stud line stud_y_mm behind the middle: in the first clamping it
    # stands over the middle T-slot (top_slab_y0_mm = slot_y - stud_y), turned
    # end for end over the front one (foot_slab_y0_mm = slot_y - slot_pitch +
    # stud_y), placing the turned foot half's cavity-rim chamfer inside the
    # spindle's Y-min reach (#4238). The datum hole sits on the middle line as
    # far in front of the middle: every later clamping picks X0 Y0 on it (the
    # bar's front edge overhangs the table, out of the spindle's reach), clear
    # of the studs in each.
    stud_y = p["stud_y_mm"]
    _agree(plan, "slab_strap_y_mm", stud_y)
    studs = [(-stud_x, stud_y), (stud_x, stud_y)]
    datum_hole = (0.0, -stud_y)
    drilled = [*studs, datum_hole]
    stud_tip = -top - p["drill_past_mm"] - _point(d1332)
    _agree(plan, "stud_tip_mm", stud_tip)
    rpm_sp, feed_sp = _setting(plan, shop, "stud spots")
    rpm_13, feed_13 = _setting(plan, shop, "stud holes")
    peck_13 = p["stud_peck_mm"]
    op13 = _op_with_cut(plan, "stud holes")[0]
    if op13.get("peck") != {"step_mm": "{{process.stud_peck_mm}}", "retract": "full"}:
        raise ValueError(
            "'stud holes' peck is not process.stud_peck_mm with full retract"
        )
    # The holes clear the blocks under the slab: side A's corner blocks
    # outside them, side B's boss blocks inside the studs (the datum hole
    # over their meeting line, probed from the top only).
    if not p["boss_block_x_mm"] < stud_x - d1332 / 2 < stud_x + d1332 / 2 < p["corner_block_inner_x_mm"]:
        raise ValueError("a stud hole meets a block under the slab")
    stud_spot_lines = [line for xy in drilled for line in _spot(xy, top, spot_z, clear)]
    stud_drill_lines = [
        line for xy in drilled for line in _pecked(xy, top, stud_tip, peck_13, clear)
    ]

    # Counterbores for the flange nuts in side A's boss, so side A's nuts and
    # stud ends sit below the top: T1 drops into each drilled hole and
    # circles out (climb), level by level. The boss is waste: file 15 frees it
    # and it comes out at the bench.
    cb_r = p["stud_cbore_dia_mm"] / 2
    cb_floor = top - p["stud_cbore_depth_mm"]
    if d >= d1332:
        raise ValueError("the end mill does not drop into a stud hole")
    if cb_r < NUT_RADIUS_MM:
        raise ValueError("a counterbore does not take its flange nut")
    for x, y in studs:
        if max(abs(x), abs(y)) + cb_r > boss - 1e-9:
            raise ValueError(
                f"the counterbore at X{x:g} reaches past the boss into the part"
            )
    cb_rings = math.ceil((cb_r - r) / (d / 3) - 1e-9)
    cbore_lines = []
    for x, y in studs:
        cbore_lines += [
            f"G0 Z{_r(clear):.3f}",
            f"G0 X{_r(x):.3f} Y{_r(y):.3f}",
            f"G0 Z{_r(top + SAFE_MM):.3f}",
        ]
        for z in _levels(top, cb_floor, p["rough_level_max_mm"]):
            cbore_lines.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
            for i in range(1, cb_rings + 1):
                rho = (cb_r - r) * i / cb_rings
                cbore_lines += [
                    f"G1 X{_r(x + rho):.3f} Y{_r(y):.3f} F{{feed}}",
                    f"G3 X{_r(x + rho):.3f} Y{_r(y):.3f} I{_r(-rho):.3f} J0.000 F{{feed}}",
                ]
            cbore_lines.append(f"G1 X{_r(x):.3f} Y{_r(y):.3f} F{{feed}}")
        cbore_lines.append(f"G1 Z{_r(top + SAFE_MM):.3f} F{{feed}}")
    cbore_lines.append(f"G0 Z{_r(clear):.3f}")

    # --- File 15: the cavity slot through the web (side B up) -------------------
    # The slot stops cavity_floor_mm above the web's A face: under side A's
    # groove apex (so the slot meets the groove and the wall is parted all
    # round) and no higher than the groove's chamfer on the wall (so the
    # finished wall runs into it). Nothing is cut at or below the A face. The
    # boss stays on four tabs, the last level left standing at each, so the
    # frame is held through them by the boss's studs until the bench saws
    # them.
    floor_up = p["cavity_floor_mm"]
    if not floor_up < c:
        raise ValueError("the cavity slot stops above the groove's chamfer on the wall")
    if not 0 < floor_up < c + e:
        raise ValueError("the cavity slot does not reach side A's groove")
    _agree(plan, "groove_depth_mm", c + e)
    _agree(plan, "groove_overlap_mm", c + e - floor_up)
    cav_levels = _levels(web, -web + floor_up, p["cavity_level_mm"])
    _agree(plan, "cavity_depth_mm", 2 * web - floor_up)
    if not math.isclose(
        _cut(plan, "cavity rough", "axial_doc_mm"),
        web - cav_levels[0],
        abs_tol=PLAN_TOL_MM,
    ):
        raise ValueError("'cavity rough' axial_doc_mm is not the cavity's level")
    # A tab's top lies between the last two levels: the finish loop hops it
    # at its top; the slot loop of the last level, which the outline check
    # reads as clearing and so wants on a level, hops it one level up.
    if len(cav_levels) < 2:
        raise ValueError("the cavity's tabs need a level above the last")
    tab_floor = cav_levels[-1]
    tab_top = tab_floor + p["tab_thickness_mm"]
    if not tab_top < cav_levels[-2] - PLAN_TOL_MM:
        raise ValueError("a cavity tab stands into the level above the last")
    # The groove runs on under each tab: what holds the tab across the cavity
    # line is the metal between the groove's apex and the tab's top.
    ligament = floor_up + p["tab_thickness_mm"] - (c + e)
    if ligament <= 0:
        raise ValueError("side A's groove cuts through the cavity tabs")
    _agree(plan, "tab_ligament_mm", ligament)
    tab_w, tab_at = p["tab_width_mm"], p["tab_station_mm"]
    tab_half = tab_w / 2 + r
    # Each tab stands on its own side: the -Y/+Y tabs along X on the cavity's
    # Y walls, the +X/-X tabs along Y on its X walls.
    side = {"x": (cav_x, cav_y), "y": (cav_y, cav_x)}
    for along_half, _wall in side.values():
        if tab_at + tab_half > along_half - g["cavity_r"] - 1.0 or tab_at - tab_half < 1.0:
            raise ValueError("a cavity tab reaches a corner arc or the loop's start")
    # Pinwheel: each tab tab_station_mm from its side's middle, so the
    # middles (the probe's touches) stay clean. Box: along the wall the tab
    # and the cutter; across it from behind the wall to past the rough path.
    cavity_tabs = []
    for name, axis, at, sign in (
        ("-Y", "x", tab_at, -1),
        ("+X", "y", tab_at, 1),
        ("+Y", "x", -tab_at, 1),
        ("-X", "y", -tab_at, -1),
    ):
        wall_half = side[axis][1]
        across = (wall_half - r - a - 0.5, wall_half + 0.5)
        along = [at - tab_half, at + tab_half]
        wall = sorted((sign * across[0], sign * across[1]))
        box = {"x": along, "y": wall} if axis == "x" else {"x": wall, "y": along}
        cavity_tabs.append(
            {
                "name": f"cavity tab {name}",
                **box,
                "top": _r(tab_top),
                "floor": _r(tab_floor),
                "thickness": p["tab_thickness_mm"],
            }
        )

    # --- Setups 5 and 6's jacks (the plan's Holding) -----------------------------
    # Seven, under side A's slant face just inside the outline, set the same
    # in both clampings (each cuts the back of the slab): three in the back
    # row (the corners and the middle), two at the end faces' middles, two
    # under the end faces front_jack_y_mm in front of the middle (the slab's
    # front stands off the table, and nothing in front of them is cut). Each
    # stands on the rim (outside the pocket, inside the outline), whose slant
    # face lies at least the top edge's half width off the mid-plane on side
    # A: below every side-B cut, which reaches outline_past_mm past it.
    # Against the rigidity screen: the largest slab stands no more than
    # OVERHANG_MAX_MM past the back and end jacks, its back corners no
    # farther from the corner jacks, no two neighbouring jacks stand
    # SPAN_MAX_MM apart, and (below, with the clampings) no cut lies more
    # than OVERHANG_MAX_MM in front of the front row.
    jx, jy, fjy = p["rim_jack_x_mm"], p["rim_jack_y_mm"], p["front_jack_y_mm"]
    jacks = [(-jx, jy), (0.0, jy), (jx, jy), (-jx, 0.0), (jx, 0.0), (-jx, -fjy), (jx, -fjy)]
    for x, y in jacks:
        on_rim = abs(x) > g["pocket_x"] or abs(y) > g["pocket_y"]
        if not (abs(x) < xe and abs(y) < yt) or not on_rim:
            raise ValueError(
                f"a jack at X{x:g} Y{y:g} is not on the rim inside the outline"
            )
    if not g["zt"] > -bottom:
        raise ValueError("side B's cuts reach the slant face under the jacks")
    corner = math.hypot(xs - jx, ys - jy)
    if (
        corner > OVERHANG_MAX_MM
        or xs - jx > OVERHANG_MAX_MM
        or ys - jy > OVERHANG_MAX_MM
    ):
        raise ValueError(f"the slab stands {corner:.1f} past its corner jacks")
    if max(jx, jy, fjy) > SPAN_MAX_MM:
        raise ValueError("two neighbouring jacks stand more than the span screen apart")

    def tabbed(seq, z: float, over: float) -> list[str]:
        """The loop at z, hopping each tab level at ``over``."""
        if z > tab_top - 1e-9:
            return _loop_gcode(seq, z, clockwise=False)
        out = []
        for el in seq:
            if el[0] != "line":
                out += _loop_gcode([el], z, clockwise=False)
                continue
            (x0, y0), (x1, y1) = el[1], el[2]
            k = 0 if abs(x1 - x0) > abs(y1 - y0) else 1  # the axis the line runs along
            s0, s1 = (x0, x1) if k == 0 else (y0, y1)
            fixed = y0 if k == 0 else x0
            for tab in cavity_tabs:
                lo, hi = tab["x" if k == 0 else "y"]
                other = tab["y" if k == 0 else "x"]
                if not (
                    other[0] <= fixed <= other[1]
                    and min(s0, s1) < lo
                    and hi < max(s0, s1)
                ):
                    continue
                first, last = (lo, hi) if s1 > s0 else (hi, lo)
                for s, zz, feed in (
                    (first, z, "feed"),
                    (first, over, "feed"),
                    (last, over, "feed"),
                    (last, z, "plunge"),
                ):
                    xy = (s, fixed) if k == 0 else (fixed, s)
                    out.append(
                        f"G1 X{_r(xy[0]):.3f} Y{_r(xy[1]):.3f} Z{_r(zz):.3f} F{{{feed}}}"
                    )
            out += _loop_gcode([el], z, clockwise=False)
        return out

    cav_rough_seq, cav_part = _rrect_loop(
        cav_x, cav_y, g["cavity_r"], r + a, outside=False, clockwise=False
    )
    cav_fin_seq, _ = _rrect_loop(
        cav_x, cav_y, g["cavity_r"], r, outside=False, clockwise=False
    )
    cstart = cav_rough_seq[0][1]
    cavity_lines = [
        f"G0 Z{_r(clear):.3f}",
        f"G0 X{_r(cstart[0]):.3f} Y{_r(cstart[1]):.3f}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
        f"G1 Z{_r(web + SAFE_MM):.3f} F{{feed}}",
    ]
    for z in cav_levels:
        cavity_lines.append(f"G1 Z{_r(z):.3f} F{{plunge}}")
        cavity_lines += tabbed(cav_rough_seq, z, cav_levels[-2])
    # The finish loop follows the last level without lifting: from the rough
    # loop's start (in the slot just cut) square out to the wall, round
    # (over the tabs), and back, then up the cleared slot.
    fstart = cav_fin_seq[0][1]
    cavity_lines += [
        f"G1 X{_r(fstart[0]):.3f} Y{_r(fstart[1]):.3f} F{{feed}}",
        *tabbed(cav_fin_seq, cav_levels[-1], tab_top),
        f"G1 X{_r(cstart[0]):.3f} Y{_r(cstart[1]):.3f} F{{feed}}",
        f"G1 Z{_r(top + SAFE_MM):.3f} F{{feed}}",
        f"G0 Z{_r(clear):.3f}",
    ]

    # --- File 01: foot holes (the slab standing on the table, FOOT edge up) ----
    # Z0 the FOOT edge. The foot face lies the bar's half width less the
    # part's half height below it: the drill's full diameter passes the
    # widest bar's foot.
    d516 = _shop_tool(plan, shop, "drill-5-16")["diameter_mm"]
    for x, z, nominal, band_dia in g["holes"]:
        if not band_dia[0] - 0.001 <= d516 <= band_dia[1] + 0.001:
            raise ValueError(f"5/16 Ø{d516} is outside the foot hole's band {band_dia}")
    foot = g["foot_thickness"]
    edge_y = p["blank_y_in"] * IN / 2
    margin_max = ys + g["yf"]
    _agree(plan, "foot_margin_max_mm", margin_max)
    foot_tip = -(margin_max + foot + p["drill_past_mm"] + _point(d516))
    _agree(plan, "foot_tip_mm", foot_tip)
    _agree(plan, "foot_clear_mm", SAFE_MM + FOOT_CLEAR_MM)
    foot_spot_z = -_spot_depth(spot_dia)
    foot_xy = [(x, z) for x, z, _n, _b in g["holes"]]
    for x, z in foot_xy:
        if abs(z) - d516 / 2 <= web:
            raise ValueError("a foot hole's drill meets the web below the foot")
        # The drill's end lies in what the pocket clears: inside the pocket's
        # rectangle (its X walls beside it), short of its far (+Y) wall.
        if abs(x) + d516 / 2 >= g["pocket_x"] or -edge_y - foot_tip >= g["pocket_y"]:
            raise ValueError("a foot hole's drill ends outside the pocket")
    rpm_fd, feed_fd = _setting(plan, shop, "foot holes")
    foot_clear = SAFE_MM + FOOT_CLEAR_MM
    foot_spot_lines = [
        line for xy in foot_xy for line in _spot(xy, 0.0, foot_spot_z, foot_clear)
    ]
    foot_drill_lines = [
        line for xy in foot_xy for line in _pecked(xy, 0.0, foot_tip, None, foot_clear)
    ]

    names = {tool["id"]: tool["name"] for tool in plan["tools"]}
    numbers = {
        tool["id"]: n
        for n, tool in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # Each side's top half, and its foot half turned end for end about Z.
    frames = {
        "a1": _frame([0.0, 0.0, 0.0], [0, 1, 0], [0, 0, 1]),
        "a2": _frame([0.0, 0.0, 0.0], [0, -1, 0], [0, 0, 1]),
        "b1": _frame([0.0, 0.0, 0.0], [0, 1, 0], [0, 0, -1]),
        "b2": _frame([0.0, 0.0, 0.0], [0, -1, 0], [0, 0, -1]),
        "foot": _frame([0.0, -edge_y, 0.0], [0, 0, 1], [0, -1, 0]),
    }
    slab = [[-xs, xs], [-ys, ys], [-top, top]]
    stocks = {
        **{key: slab for key in ("a1", "a2", "b1", "b2")},
        "foot": [[-xs, xs], [-top, top], [-2 * ys, 0.0]],
    }
    for key, frame in frames.items():
        (x0, x1), (y0, y1), (z0, z1) = stocks[key]
        for corner in ([-xe, g["yf"], -g["zf"]], [xe, yt, g["zf"]]):
            x, y, z = _to(frame, corner)
            if not (
                x0 - 1e-6 <= x <= x1 + 1e-6
                and y0 - 1e-6 <= y <= y1 + 1e-6
                and z0 - 1e-6 <= z <= z1 + 1e-6
            ):
                raise ValueError(f"{key}: the part is not inside its stock")

    def tool(
        tool_id: str,
        dia: float,
        shape: str,
        rpm: float,
        feed: float,
        plunge: float,
        **extra,
    ) -> dict[str, Any]:
        return {
            "tool": tool_id,
            "dia": dia,
            "shape": shape,
            "rpm": rpm,
            "feed": feed,
            "plunge": plunge,
            **extra,
        }

    em_tool = tool("em-3-8", d, "endmill", rpm_em, feed_em, plunge_em, flutes=3)
    # FreeCAD's chamfer bit takes its angle as its own shape's; no TipAngle.
    cm_tool = tool(
        "chamfer", cm["diameter_mm"], "chamfer", rpm_cm, feed_cm, plunge_cm, flutes=2
    )
    spot_tool = tool(
        "spot",
        CENTRE_DRILL["body_mm"],
        "drill",
        rpm_sp,
        feed_sp,
        feed_sp,
        tip_angle=CENTRE_DRILL["point_deg"],
    )
    jobs = [
        {
            **spot_tool,
            "label": "studs spot",
            "frame": "a1",
            "stock": stocks["a1"],
            "ops": [["stud_spot", "spot stud holes", stud_spot_lines]],
        },
        {
            **tool(
                "drill-13-32",
                d1332,
                "drill",
                rpm_13,
                feed_13,
                feed_13,
                tip_angle=DRILL_POINT_DEG,
            ),
            "label": "studs drill",
            "frame": "a1",
            "stock": stocks["a1"],
            "ops": [["stud_drill", "drill stud holes", stud_drill_lines]],
        },
        {
            **em_tool,
            "label": "studs counterbores",
            "frame": "a1",
            "stock": stocks["a1"],
            "ops": [["stud_cbore", "counterbore stud holes", cbore_lines]],
        },
    ]
    # "studs": the side whose nuts and studs stand while the section runs.
    for side in ("a", "b"):
        for n, half in enumerate(halves, 1):
            frame = f"{side}{n}"
            for key, label, lines in (
                ("rough", "rough levels", rough[half]),
                ("floor", "floor finish", floor_lines[half]),
                ("walls", "pocket walls", walls[half]),
                ("outline", "outline finish", outline[half]),
                ("slant", "slant finish", slant[half]),
            ):
                jobs.append(
                    {
                        **em_tool,
                        "label": f"{frame} {label}",
                        "frame": frame,
                        "stock": stocks[frame],
                        "studs": side,
                        "ops": [[f"{frame}_{key}", label, lines]],
                    }
                )
            jobs.append(
                {
                    **cm_tool,
                    "label": f"{frame} chamfers",
                    "frame": frame,
                    "stock": stocks[frame],
                    "studs": side,
                    "ops": [[f"{frame}_chamfer", "chamfers", chamfers[(side, half)]]],
                }
            )
    jobs.append(
        {
            **em_tool,
            "label": "cavity",
            "frame": "b2",
            "stock": stocks["b2"],
            "studs": "b",
            "ops": [["cavity", "cavity", cavity_lines]],
        }
    )
    jobs.append(
        {
            **cm_tool,
            "label": "cavity rim",
            "frame": "b2",
            "stock": stocks["b2"],
            "studs": "b",
            "ops": [["b_cavity_chamfer", "cavity rim chamfer", cavity_chamfer]],
        }
    )
    jobs += [
        {
            **spot_tool,
            "label": "foot spot",
            "frame": "foot",
            "stock": stocks["foot"],
            "ops": [["foot_spot", "spot foot holes", foot_spot_lines]],
        },
        {
            **tool(
                "drill-5-16",
                d516,
                "drill",
                rpm_fd,
                feed_fd,
                feed_fd,
                tip_angle=DRILL_POINT_DEG,
            ),
            "label": "foot drill",
            "frame": "foot",
            "stock": stocks["foot"],
            "ops": [["foot_drill", "drill foot holes", foot_drill_lines]],
        },
    ]

    # --- Checks ------------------------------------------------------------------
    # Each side's nuts sit on their seat: side A's on its counterbores'
    # floors, side B's on the boss's uncut face; each stud's end at most
    # stud_above_seat_mm above it. The studs in each clamping's frame: the
    # second clamping of each side turned end for end (the pairs are
    # symmetric in X, so turning end over end leaves them where they were).
    seats = {"a": cb_floor, "b": top}
    stud_end = {side: seat + p["stud_above_seat_mm"] for side, seat in seats.items()}
    studs_in = {
        f"{side}{n}": [(x, y) if n == 1 else (-x, -y) for x, y in studs]
        for side in seats
        for n in (1, 2)
    }
    nuts = {
        frame: [
            {
                "name": f"stud at X{x:g} Y{y:g}",
                "centre": [x, y],
                "radius": NUT_RADIUS_MM,
                "z_top": stud_end[frame[0]],
            }
            for x, y in at
        ]
        for frame, at in studs_in.items()
    }
    # The spindle nose over the studs, in every section cut with the studs
    # in, every tool: each move whose path passes within the nose's radius of
    # a nut keeps the nose's face clear above the stud's end.
    nose_reach = p["spindle_nose_dia_max_mm"] / 2 + NUT_RADIUS_MM
    # Both tools in the R8 collet: the face is the tip plus the collet's
    # gauge and the tool's projection. Each keeps COLLET_GRIP_MIN_DIA of its
    # diameters in the collet, and the collet stays above the stock's top.
    projection_of = {
        "em-3-8": p["em_projection_mm"],
        "chamfer": p["chamfer_projection_mm"],
    }
    overall_of = {"em-3-8": p["em_overall_mm"], "chamfer": p["chamfer_overall_mm"]}
    for tool_id, projection in projection_of.items():
        grip = overall_of[tool_id] - projection
        if grip < COLLET_GRIP_MIN_DIA * _shop_tool(plan, shop, tool_id)["diameter_mm"]:
            raise ValueError(
                f"{tool_id}: {projection:g} out of the collet leaves {grip:.2f} of its "
                f"{overall_of[tool_id]:g} length in it, under {COLLET_GRIP_MIN_DIA:g} diameters"
            )
    for job in jobs:
        side = job.get("studs")
        if side is None:
            continue
        if job["tool"] not in projection_of:
            raise ValueError(
                f"{job['label']}: no holder face for {job['tool']} over the studs"
            )
        projection = projection_of[job["tool"]]
        face = p["r8_collet_gauge_mm"] + projection
        for key, _label, lines in job["ops"]:
            pos = [0.0, 0.0, clear]
            for line in lines:
                words = {w[0]: float(w[1:]) for w in line.split() if w[0] in "XYZ"}
                if not words:
                    continue
                end = [words.get(axis, pos[i]) for i, axis in enumerate("XYZ")]
                low = min(pos[2], end[2])
                if low + projection < top + SAFE_MM:
                    raise ValueError(
                        f"{key}: the collet comes down to the stock's top (tip Z{low:.3f})"
                    )
                for sx, sy in studs_in[job["frame"]]:
                    if (
                        _segment_distance(pos[:2], end[:2], (sx, sy)) < nose_reach
                        and low + face < stud_end[side] + NOSE_CLEAR_MM
                    ):
                        raise ValueError(
                            f"{key}: the spindle nose comes within {NOSE_CLEAR_MM} of the stud at X{sx:g} "
                            f"(tip Z{low:.3f}); lower process.stud_above_seat_mm"
                        )
                pos = end
    # A strap's lane runs out to its stud and heel, past the table's reach.
    far = 1000.0
    end_straps = [
        _box(
            "west strap",
            (-far, -p["slab_strap_x_mm"] + STRAP_NOSE_MM),
            (
                p["slab_strap_y_mm"] - STRAP_HALF_WIDTH_MM,
                p["slab_strap_y_mm"] + STRAP_HALF_WIDTH_MM,
            ),
            top + STRAP_HEIGHT_MM,
        ),
        _box(
            "east strap",
            (p["slab_strap_x_mm"] - STRAP_NOSE_MM, far),
            (
                p["slab_strap_y_mm"] - STRAP_HALF_WIDTH_MM,
                p["slab_strap_y_mm"] + STRAP_HALF_WIDTH_MM,
            ),
            top + STRAP_HEIGHT_MM,
        ),
    ]
    # File 01 (Setup 2): a step clamp on the FOOT edge's middle line at each
    # end, its toe foot_clamp_toe_mm in from the shortest slab's sawn end;
    # its stud stands FOOT_STUD_TOP_MM over the table, the narrowest bar's
    # FOOT edge (Z0) lowest under it.
    toe_x = p["blank_length_min_mm"] / 2 - p["foot_clamp_toe_mm"]
    foot_clamp_top = FOOT_STUD_TOP_MM - p["bar_width_min_mm"]
    foot_clamps = [
        _box(
            f"{name} step clamp",
            (-far, -toe_x + STRAP_NOSE_MM)
            if name == "west"
            else (toe_x - STRAP_NOSE_MM, far),
            (-STRAP_HALF_WIDTH_MM, STRAP_HALF_WIDTH_MM),
            foot_clamp_top,
        )
        for name in ("west", "east")
    ]
    # The pocket ring each half's floor leaves cleared, in its clamping's
    # frame: the top half's at or behind the joint, the foot half's in front
    # of it (each half's floor passes reach a cutter radius past it).
    ring_points = {half: [] for half in halves}
    for x in np.arange(-g["pocket_x"] + a + 1.0, g["pocket_x"] - a - 1.0 + 1e-9, 5.0):
        for y in np.arange(-g["pocket_y"] + a + 1.0, g["pocket_y"] - a - 1.0 + 1e-9, 5.0):
            # Between the boss and the cavity line is waste file 15 cuts out.
            if (abs(x) <= cav_x - 1.0 and abs(y) <= cav_y - 1.0) or not bool(
                _rrect_inside(
                    np,
                    np.array([x]),
                    np.array([y]),
                    g["pocket_x"] - a - 1.0,
                    g["pocket_y"] - a - 1.0,
                    g["pocket_r"] - a - 1.0,
                )[0]
            ):
                continue
            if y >= joint:
                ring_points["top"].append([_r(x), _r(y)])
            else:
                ring_points["foot"].append(_turn_xy((x, y)))
    # The finish passes meet only the stock their cuts declare: the rough's
    # last level has swept every point an allowance (and STOCK_TOL_MM) off the
    # pocket walls and the outline, and each floor pass, over stock standing as
    # the program leaves it, meets the allowance's depth and no wall.
    m_ = a + STOCK_TOL_MM
    allowance_lines: dict[str, dict[str, list[list[float]]]] = {}
    for half, s in (("top", 1), ("foot", -1)):
        allowance_lines[half] = {
            name: [
                [_r(x), _r(y)] if half == "top" else _turn_xy((x, y))
                for x, y in _wall_path(hx, hy, corner, joint, s, 1)[0]
            ]
            for name, hx, hy, corner in (
                ("pocket", g["pocket_x"] - m_, g["pocket_y"] - m_, g["pocket_r"] - m_),
                ("outline", xe + m_, yt + m_, 0.0),
            )
        }
    floor_stock = {
        "stock": [[-xs, xs], [-ys, ys], [bottom, top]],
        "radius": r,
        "max_radial": None,
        "max_axial": a,
        "z": _r(web),
        "cell": 0.1,
    }
    # The foot half starts with the pocket as the top half's clamping left it:
    # roughed as far as its last station's cutter reached, the web finished as
    # far as its last floor pass's, the boss standing.
    pocket_span = [a - g["pocket_x"], g["pocket_x"] - a]
    last_floor = min(y for y in floor_ys if y >= joint)
    floor_tops = {
        "top": [],
        "foot": [
            {"x": pocket_span, "y": [a - g["pocket_y"], r - rough_ys[split]], "z_top": floor_rough},
            {"x": pocket_span, "y": [a - g["pocket_y"], r - last_floor], "z_top": web},
            {"x": [-boss, boss], "y": [-boss, boss], "z_top": top},
        ],
    }
    expect: list[list[Any]] = []
    program_names = [name for name, _ops in PROGRAMS]
    fr_foot, fr01, fr_cavity = program_names[0], program_names[1], program_names[-1]
    # Each side's half: its mill, walls and outline files.
    half_files = {
        (side, half): program_names[2 + 3 * i : 5 + 3 * i]
        for i, (side, half) in enumerate((s, h) for s in ("a", "b") for h in halves)
    }

    def hole_checks(centres, bottom_z, radius, z_top, boxes):
        return [
            [
                "holes",
                {"centres": [list(c) for c in centres], "z_bottom": _r(bottom_z)},
            ],
            [
                "rapids_clear",
                {"z_top": z_top, "open_holes": [list(c) for c in centres]},
            ],
            ["vertical_below_top", {"z_top": z_top}],
            ["air_feed", {"z_top": z_top}],
            ["keep_out", {"radius": radius, "boxes": boxes}],
        ]

    for k_, checks in enumerate(
        (
            hole_checks(drilled, spot_z, CENTRE_DRILL["body_mm"] / 2, top, end_straps),
            hole_checks(drilled, stud_tip, d1332 / 2, top, end_straps),
        )
    ):
        expect += [[f"{fr01}@{k_}", check, kwargs] for check, kwargs in checks]
    expect += [
        [
            fr01,
            "tool_changes",
            {
                "z_top": top,
                "tools": [numbers["spot"], numbers["drill-13-32"], numbers["em-3-8"]],
                "loads_first": True,
            },
        ],
        [fr01, "spindle", {"rpm": [[rpm_sp], [rpm_13], [rpm_em]]}],
        [fr01, "pauses", {"z_top": top, "count": 0}],
        [fr01, "depth", {"z_min": _r(stud_tip)}],
        [f"{fr01}@2", "depth", {"z_min": _r(cb_floor)}],
        [f"{fr01}@2", "rapids_clear", {"z_top": top}],
        [f"{fr01}@2", "feed_out", {"z_top": top}],
        [f"{fr01}@2", "air_feed", {"z_top": top}],
        [f"{fr01}@2", "keep_out", {"radius": r, "boxes": end_straps}],
    ]

    def half_checks(side: str, half: str) -> None:
        mill, walls_name, outline_name = half_files[(side, half)]
        frame = f"{side}{halves.index(half) + 1}"
        common = [
            ["rapids_clear", {"z_top": top}],
            ["feed_out", {"z_top": top}],
            ["air_feed", {"z_top": top}],
            ["keep_out", {"radius": r, "circles": nuts[frame]}],
        ]

        def leads(points, z: float) -> list[dict[str, Any]]:
            return [
                {"centre": [_r(pt[0]), _r(pt[1])], "radius": a + OUTLINE_TOL_MM, "levels": [_r(z)]}
                for pt in points
            ]

        expect.extend(
            [
                [
                    mill,
                    "tool_changes",
                    {"z_top": top, "tools": [numbers["em-3-8"]], "loads_first": True},
                ],
                [mill, "spindle", {"rpm": rpm_em}],
                [mill, "pauses", {"z_top": top, "count": 0}],
                [mill, "depth", {"z_min": _r(bottom)}],
                *([mill, check, kwargs] for check, kwargs in common),
                [mill, "cleared", {"points": ring_points[half], "radius": r, "z": _r(web)}],
                [mill, "cleared", {"points": allowance_lines[half]["pocket"], "radius": r, "z": _r(floor_rough)}],
                [mill, "cleared", {"points": allowance_lines[half]["outline"], "radius": r, "z": _r(bottom)}],
                [mill, "engagement", {**floor_stock, "tops": floor_tops[half]}],
                [
                    walls_name,
                    "tool_changes",
                    {"z_top": top, "tools": [numbers["em-3-8"]], "loads_first": True},
                ],
                [walls_name, "spindle", {"rpm": rpm_em}],
                [walls_name, "pauses", {"z_top": top, "count": 0}],
                [walls_name, "depth", {"z_min": _r(web)}],
                *([walls_name, check, kwargs] for check, kwargs in common),
                [
                    walls_name,
                    "outline",
                    {
                        "elements": wall_parts[half],
                        "passes": [{"offset": r, "levels": [_r(web)]}],
                        "leads": leads(wall_leads[half], web),
                        "z_top": top,
                        "cut": "climb",
                        "part": "right",
                    },
                ],
                [
                    outline_name,
                    "tool_changes",
                    {
                        "z_top": top,
                        "tools": [numbers["em-3-8"], numbers["chamfer"]],
                        "loads_first": True,
                    },
                ],
                [outline_name, "spindle", {"rpm": [[rpm_em], [rpm_cm]]}],
                [outline_name, "pauses", {"z_top": top, "count": 0}],
                [outline_name, "depth", {"z_min": _r(bottom)}],
                *([f"{outline_name}@0", check, kwargs] for check, kwargs in common),
                [
                    f"{outline_name}@0",
                    "outline",
                    {
                        "elements": out_parts[half],
                        "passes": [{"offset": r, "levels": [_r(bottom)]}],
                        "leads": leads(out_leads[half], bottom),
                        "z_top": top,
                        "cut": "climb",
                        "part": "right",
                    },
                ],
                [f"{outline_name}@1", "depth", {"z_min": _r(chamfer_low[(side, half)])}],
                [f"{outline_name}@1", "rapids_clear", {"z_top": top}],
                [f"{outline_name}@1", "feed_out", {"z_top": top}],
                [f"{outline_name}@1", "air_feed", {"z_top": top}],
                [
                    f"{outline_name}@1",
                    "keep_out",
                    {"radius": cm_r, "circles": nuts[frame]},
                ],
            ]
        )

    # The slant finish's lowest point is the top edge's (checked above): the
    # mill program's depth is the outline's bottom, the levels' last.

    for side in ("a", "b"):
        for half in halves:
            half_checks(side, half)
    expect += [
        [
            fr_cavity,
            "tool_changes",
            {
                "z_top": top,
                "tools": [numbers["em-3-8"], numbers["chamfer"]],
                "loads_first": True,
            },
        ],
        [fr_cavity, "spindle", {"rpm": [[rpm_em], [rpm_cm]]}],
        [fr_cavity, "pauses", {"z_top": top, "count": 0}],
        [fr_cavity, "depth", {"z_min": _r(min(cav_levels[-1], cavity_chamfer_low))}],
        [f"{fr_cavity}@0", "rapids_clear", {"z_top": top}],
        [f"{fr_cavity}@0", "feed_out", {"z_top": top}],
        [f"{fr_cavity}@0", "air_feed", {"z_top": top}],
        [f"{fr_cavity}@0", "keep_out", {"radius": r, "circles": nuts["b2"]}],
        # The boss stands on its tabs and studs while the rim is chamfered.
        [f"{fr_cavity}@1", "depth", {"z_min": _r(cavity_chamfer_low)}],
        [f"{fr_cavity}@1", "rapids_clear", {"z_top": top}],
        [f"{fr_cavity}@1", "feed_out", {"z_top": top}],
        [f"{fr_cavity}@1", "air_feed", {"z_top": top}],
        [f"{fr_cavity}@1", "keep_out", {"radius": cm_r, "circles": nuts["b2"]}],
        [
            f"{fr_cavity}@0",
            "outline",
            {
                "elements": _elements(cav_part, OUTLINE_TOL_MM),
                # The slot levels clear inside the finish pass (as
                # ch_connecting_rod's bore); the finish loop's step out from
                # the last level's slot and back to it run inside that slot.
                "passes": [{"offset": r, "levels": [_r(cav_levels[-1])]}],
                "clearing": [
                    {"x": [_r(-cav_x), _r(cav_x)], "levels": [_r(z) for z in cav_levels]}
                ],
                "leads": [
                    {
                        "centre": [_r(cstart[0]), _r(cstart[1])],
                        "radius": a + OUTLINE_TOL_MM,
                        "levels": [_r(cav_levels[-1])],
                    }
                ],
                "tabs": cavity_tabs,
                "z_top": web,
                "cut": "climb",
                "part": "right",
            },
        ],
    ]
    for k_, checks in enumerate(
        (
            hole_checks(
                foot_xy, foot_spot_z, CENTRE_DRILL["body_mm"] / 2, 0.0, foot_clamps
            ),
            hole_checks(foot_xy, foot_tip, d516 / 2, 0.0, foot_clamps),
        )
    ):
        expect += [[f"{fr_foot}@{k_}", check, kwargs] for check, kwargs in checks]
    expect += [
        [
            fr_foot,
            "tool_changes",
            {
                "z_top": 0.0,
                "tools": [numbers["spot"], numbers["drill-5-16"]],
                "loads_first": True,
            },
        ],
        [fr_foot, "spindle", {"rpm": [[rpm_sp], [rpm_fd]]}],
        [fr_foot, "pauses", {"z_top": 0.0, "count": 0}],
        [fr_foot, "depth", {"z_min": _r(foot_tip)}],
    ]

    # --- The clampings and their reach on the table (#4225/#4238) -----------
    # The slab's middle stands top_slab_y0_mm behind the table's front edge in
    # each side's top-half clamping (the stud line over the middle T-slot) and
    # foot_slab_y0_mm turned end for end (over the front T-slot); Setup 2's
    # slab stands on the middle slot. Each clamping reaches its files' moves
    # and the plan's touches and trams, in its own frame: the sawn ends'
    # touches and tram (from 1/4 in in from the far bar edge), the slot's
    # walls, the datum hole and the stud holes, the pocket's back wall and its
    # X walls, the tram along the first clamping's end face, the jacks' check
    # touches over each row. The plan prints each half's extremes for the jog
    # checks.
    _agree(plan, "slot_y_mm", p["table_depth_mm"] / 2)
    _agree(plan, "wall_probe_y_mm", (g["pocket_y"] - g["pocket_r"] - joint) / 2)
    _agree(plan, "edge_y_reach_mm", top + PROBE_OFF_MM)
    _agree(plan, "top_slab_y0_mm", p["slot_y_mm"] - stud_y)
    _agree(plan, "top_slab_overhang_mm", ys - p["top_slab_y0_mm"])
    _agree(plan, "foot_slab_y0_mm", p["slot_y_mm"] - p["slot_pitch_mm"] + stud_y)
    _agree(plan, "foot_slab_overhang_mm", ys - p["foot_slab_y0_mm"])
    lines_of = {key: lines for job in jobs for key, _label, lines in job["ops"]}
    sections_of = dict(PROGRAMS)
    far = ys - EDGE_IN_MM
    back_wall = g["pocket_y"] - PROBE_OFF_MM
    probe_y = p["wall_probe_y_mm"]
    tram = [
        -joint - p["tram_clear_mm"] - p["tram_length_mm"],
        -joint - p["tram_clear_mm"],
    ]
    hole = d1332 / 2
    half_slot = p["slot_width_mm"] / 2
    jack_rows = [far, 0.0, -fjy]
    stations = {
        "edge": [-p["edge_y_reach_mm"], p["edge_y_reach_mm"]],
        "a1": [far, stud_y - half_slot, stud_y + half_slot, back_wall, probe_y],
        "a2": [stud_y - hole, stud_y + hole, *tram, back_wall, probe_y],
        "b1": [-stud_y - hole, -stud_y + hole, *jack_rows, back_wall, probe_y],
        "b2": [stud_y - hole, stud_y + hole, *tram, *jack_rows, back_wall, probe_y, -(cav_y - PROBE_OFF_MM), cav_y - PROBE_OFF_MM],
    }
    # What stands farthest back on the table in each clamping, in its frame:
    # the slab's far face (Setup 5's back-row bridging parallels extend
    # top_back_parallel_overhang_mm behind it); cam_nc holds it column_floor_mm
    # short of the column's bellows bracket at the clamping's front-most Y
    # (cnc.toml cnc.pm-30mv).
    rear = {
        "edge": top,
        "a1": ys,
        "a2": ys,
        "b1": ys + p["top_back_parallel_overhang_mm"],
        "b2": ys,
    }
    # The supports' front rows: side A's front corner blocks, side B's front
    # jacks; the slab in front of them is never cut, and they stand on the table.
    front_support = {"a": -p["front_block_y_mm"], "b": -fjy}
    for y0_key in ("top_slab_y0_mm", "foot_slab_y0_mm"):
        for side, y in front_support.items():
            if p[y0_key] + y < 0.0:
                raise ValueError(f"side {side.upper()}'s front supports stand off the table's front edge")
    clampings = []
    spans = {}
    for name, key, programs in CLAMPINGS:
        lines = [
            line
            for program in programs
            for section in sections_of[program]
            for op_key in section
            for line in lines_of[op_key]
        ]
        low, high = _y_extent(lines)
        if key != "edge" and low < front_support[key[0]] - OVERHANG_MAX_MM:
            raise ValueError(f"{name} cuts {front_support[key[0]] - low:.1f} in front of its front supports")
        spans[key] = (min(low, *stations[key]), max(high, *stations[key]))
        clampings.append(
            {
                "name": name,
                "programs": list(programs),
                "reach": {"y": [_r(y) for y in stations[key]]},
                "table_y0_mm": (
                    p["slot_y_mm"]
                    if key == "edge"
                    else p["top_slab_y0_mm"]
                    if key in ("a1", "b1")
                    else p["foot_slab_y0_mm"]
                ),
                "rear_mm": _r(rear[key]),
            }
        )
    # Each half's extremes, both sides' clampings together (the plan's jog
    # checks go to these in all of that half's clampings), and how far the
    # slab's far face stands short of the column's bracket at the front-most.
    import cam_nc

    column = cam_nc.table_y_reach_mm()["column"]
    for half, keys in (("top", ("a1", "b1")), ("foot", ("a2", "b2"))):
        low = min(spans[key][0] for key in keys)
        high = max(spans[key][1] for key in keys)
        _agree(plan, f"{half}_half_y_min_mm", low)
        _agree(plan, f"{half}_half_y_max_mm", high)
        _agree(plan, f"{half}_half_y_span_mm", high - low)
        _agree(plan, f"{half}_half_column_gap_mm", column - (ys - low))
    _agree(plan, "top_b_column_gap_mm", column - (rear["b1"] - spans["b1"][0]))

    import _cam_fixtures

    # 01-foot: slab upright on the table, two LMS 1268 step clamps along X
    # (strap 19.05 mm over Z0; coupled 3/8-16 studs 1 in past each slab end at
    # foot_clamp_top); 5/16 drill runs in the 5/16 R8 collet (foot_drill_projection_mm).
    # 02-slab..15-cavity: slab on 2 in 1-2-3 blocks (block_height_mm) over the
    # table; 15-cavity@1 uses the R8 spindle-nose height (chamfer_projection_mm +
    # r8_collet_gauge_mm) so the wider quill cylinder starts at the spindle nose
    # while the narrow R8 collet face clears the studs horizontally by > 18 mm.
    foot_half_x = p["blank_length_min_mm"] / 2
    foot_solids = [
        _cam_fixtures.table(-p["bar_width_min_mm"]),
        *_cam_fixtures.step_clamp(0, IN, -foot_half_x, -1.0, 0.0, 0.0, foot_clamp_top),
        *_cam_fixtures.step_clamp(0, IN, foot_half_x, 1.0, 0.0, 0.0, foot_clamp_top),
    ]
    slab_table = [_cam_fixtures.table(-(top + p["block_height_mm"]))]
    fixture_overrides: dict[str, dict[str, Any]] = {
        fr_foot: {
            "solids": foot_solids,
            "holders": {1: _cam_fixtures.HolderKind.R8},
            "projections": {
                0: p["spot_projection_mm"],
                1: p["foot_drill_projection_mm"],
            },
        },
        fr_cavity: {
            "extra_solids": slab_table,
            "projections": {
                1: p["chamfer_projection_mm"] + p["r8_collet_gauge_mm"],
            },
            # reach already includes r8_collet_gauge_mm (spindle nose height), so
            # pass gauge=0.0 to avoid double-counting r8_collet_gauge_mm on the quill collar.
            "gauges": {1: 0.0},
        },
    }
    for prog_name, _ops in PROGRAMS:
        if prog_name not in fixture_overrides:
            fixture_overrides[prog_name] = {"extra_solids": slab_table}
    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides=fixture_overrides,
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
        "rough_entries": rough_entries,
        "clampings": clampings,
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
            doc, f"Support {key}", ctx["step"], frame["origin"], frame["axes"]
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

"""FreeCAD CAM recipe for MHA-SM-03, the summing lever.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. Every size of the
lever comes from the feature export (the body's ends, the plate, the web's
side arcs, the pivot cylinder, the ribs' stations, crest, reach, counter
angle and corner radius, the boss, the tapped holes' places); the stock, the
hold, the allowances, the steps and the feeds from ``plan.toml``
``[parameters]`` and ``milling_cuts``; the cutters' diameters and the
cutting settings from the shop (``shop/``). Every path is written here
(``rt.custom``) from a height map of the body: the lever is the same
either side of its mid-plane, so one set of paths, computed once, is posted
for side A and mirrored for side B. Typed here, because no record carries
them: the #2 centre drill's catalogue geometry, the twist drills' 118°
point, the safe height and the height-map and sampling steps.

Route (plan text in ``plan.toml``): the Dura-Bar rectangle is faced to the
ribs' crest height on both wide faces in the vise, then clamped to the
table by an end block left solid beyond each end of the body, on 1-2-3
blocks, a jack under the middle. Side A up, then turned over about its long
axis, side B up, set by the probe in two tooling holes side A drilled
through the end blocks.

- sm-summing-lever-01-face-first / -02-face-second: the two wide faces.
- sm-summing-lever-03-side-a-rough: the 1/2 in end mill, level by level, in
  lines across the bar, leaves the allowance on every surface; then finer
  levels along the pivot cylinder and over the ribs.
- sm-summing-lever-04-side-a-finish: the 1/4 in end mill finishes the plate
  and web faces, the rib walls, the boss, the cylinder's foot and the
  outline's walls to just past the mid-plane.
- sm-summing-lever-05-side-a-round: the 1/4 in ball end mill, in passes
  across the pivot axis, finishes the cylinder, the rib tops and the R.13
  corners where each rib wall meets the cylinder.
- sm-summing-lever-06-side-a-holes: spot and drill the twenty #36 holes,
  the #25 hole through the boss and the two tooling holes.
- sm-summing-lever-07-side-b-rough, -08-side-b-finish, -09-side-b-round:
  side A's three programs, mirrored.

Every program cuts the body END_RELIEF long at each end, into the end
blocks, so no cutter's corner radius is left on the body; the end faces and
the knife stubs are cut later, from the end blocks.

Work frames (G54): X along the pivot axis (model +Z), X0 the middle rib's
centre; Y0 the pivot axis; Z0 the faced top. Side A: Y = model +X, Z = model
+Y. Side B: the same turned over about X.

Toolpath rules (owner rulings 2026-11-16): plunges at the cutting feed and
only in air, real G0 above the stock.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
from scipy import ndimage

STEM = "sm_summing_lever"
COMMENT = "MHA-SM-03 summing lever"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("sm-summing-lever-01-face-first", (("face_first",),)),
    ("sm-summing-lever-02-face-second", (("face_second",),)),
    ("sm-summing-lever-03-side-a-rough", (("a_rough",),)),
    ("sm-summing-lever-04-side-a-finish", (("a_finish",),)),
    ("sm-summing-lever-05-side-a-round", (("a_round",),)),
    (
        "sm-summing-lever-06-side-a-holes",
        (("a_spot",), ("a_drill_36",), ("a_drill_25",), ("a_drill_e",)),
    ),
    ("sm-summing-lever-07-side-b-rough", (("b_rough",),)),
    ("sm-summing-lever-08-side-b-finish", (("b_finish",),)),
    ("sm-summing-lever-09-side-b-round", (("b_round",),)),
)
# Every program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# The plan's tools the mill runs, numbered by their places in the plan's
# tool list among these.
CAM_TOOLS = ("em-half", "em-quarter", "ball-quarter", "spot", "drill-36", "drill-25", "drill-e")
# The surfacing programs are tens of thousands of short moves, more than the
# as-machined report's solid cuts can hold; test_sm_summing_lever_process.py
# checks the posted paths against the height map instead.
AS_MACHINED_NOT_COVERED = (
    "3D surfacing in tens of thousands of short moves; the process test checks "
    "every posted path against the body's height map"
)
IN = 25.4
# McMaster 2915A12, #2 plain 60° combined drill and countersink (catalogue
# geometry; the shop record carries its part number only).
CENTRE_DRILL = {
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "pilot_point_deg": 118.0,
    "body_mm": 3 / 16 * IN,
    "point_deg": 60.0,
}
DRILL_POINT_DEG = 118.0
# Rapid approach stops this far over the stock; feed from there.
SAFE_MM = 1.0
# The plan's lengths agree with the recipe's to this.
PLAN_TOL_MM = 0.01
# Height-map cell for the roughing and floor masks, and the path steps.
MASK_MM = 0.125
PATH_MM = 0.25
# A polyline keeps a point wherever dropping it would move the path by more.
CHORD_MM = 0.003
# Height the map gives to air beside the body.
AIR = -1.0e3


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
            raise ValueError(f"{what} = {value!r}: only numbers and {{{{process.…}}}} bindings are read")
        value = plan["parameters"][match.group(1)]
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    """Field ``key`` of the plan's milling cut ``name``."""
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _speed(plan: dict[str, Any], name: str) -> tuple[float, float]:
    """(rpm, mm/min) the drill cut ``name`` states; its operation prints the
    same rpm (the operator sets it at the tool change)."""
    op = _op_with_cut(plan, name)[0]
    rpm, feed = _cut(plan, name, "rpm"), _cut(plan, name, "feed_mm_min")
    if float(op["rpm"]) != rpm:
        raise ValueError(f"'{name}' rpm {rpm:g} is not its operation's {op['rpm']}")
    return rpm, feed


def _setting(plan: dict[str, Any], shop: dict[str, Any], name: str) -> tuple[float, float]:
    """(rpm, mm/min) of the shop cutting setting the operation holding cut
    ``name`` names: feed = chip load × flutes × rpm."""
    record = shop["settings"][_op_with_cut(plan, name)[0]["settings"]]
    rpm = float(record["rpm"])
    return rpm, record["chip_load_mm_per_tooth"] * record["flutes"] * rpm


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(float(value) + 0.0, 3)


def _box(name: str, x: tuple[float, float], y: tuple[float, float], z_top: float) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth below the surface at which the #2 centre drill reaches ``dia``."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not 0 < dia <= body or math.isclose(dia, pilot, abs_tol=1e-6):
        raise ValueError(f"spot Ø{dia:.3f} is not under the pilot Ø{pilot:.3f} nor between it and the body Ø{body:.3f}")
    if dia < pilot:
        return dia / 2 / math.tan(math.radians(CENTRE_DRILL["pilot_point_deg"] / 2))
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The lever's sizes from the export (mm, model frame: Z along the pivot
    axis, X across, Y through the thickness)."""
    f = features["features"]
    for name in ("plate_top", "plate_underside"):
        if f[name]["plane"]["axis"] != "y":
            raise ValueError(f"{name} is not a Y plane")
    half_t = f["plate_top"]["plane"]["value"]
    if not math.isclose(f["plate_underside"]["plane"]["value"], -half_t, abs_tol=1e-6):
        raise ValueError("the plate is not centred on the pivot axis")
    if not math.isclose(f["web"]["thickness_nominal"], 2 * half_t, abs_tol=1e-6):
        raise ValueError("the web is not the plate's thickness")
    cyl, ribs, boss, web = f["pivot_cylinder"], f["ribs"], f["boss"], f["web"]
    if any(abs(v) > 1e-9 for v in cyl["at"][:2]) or [abs(v) for v in cyl["axis"]] != [0.0, 0.0, 1.0]:
        raise ValueError("the pivot cylinder is not on the model's Z axis")
    stations = sorted(ribs["stations_z"])
    z_minus, z_plus = f["end_far"]["plane"]["value"], f["end_b"]["plane"]["value"]
    if len(stations) != 6 or not math.isclose(stations[0], z_minus) or not math.isclose(stations[-1], z_plus):
        raise ValueError("three ribs, the outer two at the body's ends, are expected")
    if not math.isclose(stations[2], -stations[3]):
        raise ValueError("the middle rib is not centred on Z0")
    crest = ribs["crest_radius_nominal"]
    if not math.isclose(-ribs["extent_y"][0], crest) or not math.isclose(ribs["extent_y"][1], crest):
        raise ValueError("the ribs' crests are not the body's highest surfaces")
    tip_x, _, tip_z = boss["at"]
    if abs(tip_z) > 1e-9 or [abs(v) for v in boss["axis"]] != [0.0, 1.0, 0.0]:
        raise ValueError("the boss is not on Z0, along Y")
    taps = f["spring_taps"]
    start = taps["at"]
    return {
        "z_minus": z_minus,
        "z_plus": z_plus,
        "half_t": half_t,
        "plate_w": f["plate_edge"]["plane"]["value"],
        "cyl_r": cyl["dia_nominal"] / 2,
        "rib_stations": stations,
        "crest_r": crest,
        "rib_reach": ribs["reach_nominal"],
        "counter_deg": ribs["counter_angle_nominal_deg"],
        "corner_r": ribs["corner_r_nominal"],
        "corner_band": tuple(ribs["corner_r"]),
        "tip_x": tip_x,
        "boss_r": boss["dia_nominal"] / 2,
        "boss_h": boss["height_nominal"] / 2,
        "arc_r": web["side_radius_nominal"],
        "arc_plus": (web["side_plus_centre"][0], web["side_plus_centre"][2]),
        "arc_minus": (web["side_minus_centre"][0], web["side_minus_centre"][2]),
        "spring_holes": [(start[0], start[2] - k * taps["pitch_basic"]) for k in range(taps["count"])],
        "spring_dia": taps["nominal_dia"],
        "boss_tap_dia": f["boss_tap"]["nominal_dia"],
        "stub_z": tuple(f["knife_stubs"]["extent_z"]),
    }


class _Surface:
    """The body's surface as a height over the mid-plane, h(x, z): the same
    on both sides. The body runs ``end_relief`` long at each end (the end
    ribs, the plate and the cylinder carried through), the end blocks beyond
    stand at +inf, air beside the body at AIR."""

    def __init__(self, g: dict[str, Any]) -> None:
        self.g = g
        relief = g["end_relief"]
        self.z0, self.z1 = g["z_minus"] - relief, g["z_plus"] + relief
        r, reach, t2 = g["crest_r"], g["rib_reach"], g["half_t"]
        theta = math.atan2(t2, reach) + math.acos(r / math.hypot(reach, t2))
        # Where the +X flank leaves the crest, tangent, for the plate at the reach.
        self.flank = (r * math.cos(theta), r * math.sin(theta))
        tip = g["tip_x"]
        # The middle rib's -X flank: tangent to the crest, from the mid-plane
        # at the boss axis.
        self.counter_x = r * r / tip
        self.counter_slope = r * math.sqrt(1 - (r / tip) ** 2) / (self.counter_x - tip)
        if not math.isclose(math.degrees(math.atan(self.counter_slope)), g["counter_deg"], abs_tol=0.01):
            raise ValueError("the middle rib's counter flank is not tangent from the boss axis")
        walls = g["rib_stations"]
        self.ribs = ((self.z0, walls[1]), (walls[2], walls[3]), (walls[4], self.z1))
        self.bays = ((walls[1], walls[2]), (walls[3], walls[4]))

    def rib(self, x: Any, middle: bool) -> Any:
        g = self.g
        r, reach, t2 = g["crest_r"], g["rib_reach"], g["half_t"]
        fx, fh = self.flank
        h = np.where(x <= fx, np.sqrt(np.clip(r * r - x * x, 0.0, None)), fh + (x - fx) * (t2 - fh) / (reach - fx))
        h = np.where(x > reach, AIR, h)
        if middle:
            h = np.where(x < self.counter_x, (x - g["tip_x"]) * self.counter_slope, h)
            return np.where(x < g["tip_x"], AIR, h)
        return np.where(x < -r, AIR, h)

    def cyl_radius(self, z: Any) -> Any:
        """The pivot cylinder's radius at ``z``: the corner radius swells it
        to the crest against each rib wall."""
        g = self.g
        rm = g["corner_r"]
        rho = np.full(np.shape(z), g["cyl_r"])
        for a, b in self.bays:
            for d in (z - a, b - z):
                ring = g["cyl_r"] + rm - np.sqrt(np.clip(rm * rm - (rm - d) ** 2, 0.0, None))
                rho = np.where((d >= 0.0) & (d < rm), np.minimum(ring, g["crest_r"]), rho)
        return rho

    def side_x(self, z: Any) -> Any:
        """X of the web's -X edge at ``z`` (the side arcs, the boss axis
        between them); +inf beyond the arcs' ends."""
        g = self.g
        out = np.full(np.shape(z), np.inf)
        for (cx, cz), sign in ((g["arc_plus"], 1.0), (g["arc_minus"], -1.0)):
            dz = z - cz
            x = cx + np.sqrt(np.clip(g["arc_r"] ** 2 - dz * dz, 0.0, None))
            out = np.where((np.abs(dz) <= g["arc_r"]) & (sign * z >= g["boss_r"]) & (x <= 0.0), x, out)
        return np.where(np.abs(z) <= g["boss_r"], g["tip_x"], out)

    def __call__(self, x: Any, z: Any) -> Any:
        g = self.g
        x, z = np.broadcast_arrays(np.asarray(x, float), np.asarray(z, float))
        t2 = g["half_t"]
        h = np.where((x >= 0.0) & (x <= g["plate_w"]), t2, AIR)
        h = np.where((x <= 0.0) & (x >= self.side_x(z)), t2, h)
        rho = self.cyl_radius(z)
        h = np.maximum(h, np.where(np.abs(x) <= rho, np.sqrt(np.clip(rho * rho - x * x, 0.0, None)), AIR))
        for index, (a, b) in enumerate(self.ribs):
            h = np.maximum(h, np.where((z >= a) & (z <= b), self.rib(x, index == 1), AIR))
        h = np.maximum(h, np.where(np.hypot(x - g["tip_x"], z) <= g["boss_r"], g["boss_h"], AIR))
        return np.where((z >= self.z0) & (z <= self.z1), h, np.inf)

    def outline_x(self, z: Any, level: float) -> Any:
        """X of the body's -X outline at height ``level`` under the faces:
        the web's edge, else the cylinder (the crest at the end ribs)."""
        g = self.g
        rho = self.cyl_radius(z)
        for index in (0, 2):
            a, b = self.ribs[index]
            rho = np.where((z >= a) & (z <= b), g["crest_r"], rho)
        high = max(level, 0.0)
        boss = g["tip_x"] - np.sqrt(np.clip(g["boss_r"] ** 2 - z * z, 0.0, None))
        web = np.where(np.abs(z) <= g["boss_r"], boss, self.side_x(z))
        return np.minimum(web, -np.sqrt(np.clip(rho * rho - high * high, 0.0, None)))


class _Path:
    """Moves of one operation in the side's own coordinates (x across, z
    along the pivot, h over the mid-plane): ``("R", x, z, h)`` rapid,
    ``("F", x, z, h)`` feed."""

    def __init__(self, top: float, clear: float) -> None:
        self.top, self.clear = top, clear
        self.moves: list[tuple[str, float, float, float]] = []
        self.at: tuple[float, float, float] | None = None
        self.entries: list[tuple[float, float, float]] = []

    def enter(self, x: float, z: float, h: float) -> None:
        """Rapid over (x, z), feed straight down to ``h``."""
        self.retract()
        self.moves += [("R", x, z, self.clear), ("R", x, z, self.top + SAFE_MM), ("F", x, z, h)]
        self.entries.append((x, z, h))
        self.at = (x, z, h)

    def cut(self, x: float, z: float, h: float | None = None) -> None:
        assert self.at is not None
        h = self.at[2] if h is None else h
        if (x, z, h) != self.at:
            self.moves.append(("F", x, z, h))
            self.at = (x, z, h)

    def follow(self, points: Any, h: float | None = None) -> None:
        for point in points:
            self.cut(float(point[0]), float(point[1]), h if len(point) < 3 else float(point[2]))

    def retract(self) -> None:
        if self.at is not None:
            self.moves.append(("R", self.at[0], self.at[1], self.clear))
            self.at = None

    def gcode(self, sign: float) -> list[str]:
        """G-code in the side's work frame: X = z, Y = ``sign`` × x, Z = h
        under the top."""
        lines, fed = [], False
        last: tuple[float, float, float] | None = None
        for kind, x, z, h in self.moves:
            here = (_r(z), _r(sign * x), _r(h - self.top))
            if here == last:
                continue
            words = "".join(
                f" {axis}{value:.3f}"
                for axis, value, old in zip("XYZ", here, last or (None, None, None), strict=True)
                if value != old
            )
            if kind == "R":
                lines.append(f"G0{words}")
                fed = False
            else:
                lines.append(f"G1{words}" + ("" if fed else " F{feed}"))
                fed = True
            last = here
        return lines


def _thin(points: Any) -> Any:
    """``points`` (n × k) without those within CHORD_MM of the chord between
    the kept neighbours (Douglas-Peucker)."""
    points = np.asarray(points, float)
    keep = np.zeros(len(points), bool)
    keep[[0, -1]] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        chord = points[b] - points[a]
        rel = points[a + 1:b] - points[a]
        length = float(np.linalg.norm(chord))
        if length < 1e-12:
            dist = np.linalg.norm(rel, axis=1)
        else:
            along = np.clip(rel @ chord / length**2, 0.0, 1.0)
            dist = np.linalg.norm(rel - along[:, None] * chord, axis=1)
        worst = int(np.argmax(dist))
        if dist[worst] > CHORD_MM:
            keep[a + 1 + worst] = True
            stack += [(a, a + 1 + worst), (a + 1 + worst, b)]
    return points[keep]


def _grid(surface: _Surface, margin: float) -> tuple[Any, Any, Any]:
    g = surface.g
    xs = np.arange(g["stock_x"][0] - margin, g["stock_x"][1] + margin + MASK_MM / 2, MASK_MM)
    zs = np.arange(surface.z0 - margin, surface.z1 + margin + MASK_MM / 2, MASK_MM)
    return xs, zs, surface(xs[:, None], zs[None, :])


def _allowed(height: Any, level: float, radius: float, allowance: float) -> Any:
    """Cells a flat cutter's centre may take at ``level``: ``radius`` +
    ``allowance`` (and a cell) clear of every surface standing higher than
    ``level`` less the allowance, ``radius`` clear of the end blocks."""
    block = np.isinf(height)
    part = ~block & (height + allowance > level + 1e-9)
    ok = ndimage.distance_transform_edt(~part) * MASK_MM > radius + allowance + MASK_MM
    return ok & (ndimage.distance_transform_edt(~block) * MASK_MM >= radius + MASK_MM / 2)


def _runs(column: Any) -> list[tuple[int, int]]:
    padded = np.concatenate(([False], column, [False]))
    change = np.flatnonzero(padded[1:] != padded[:-1])
    return [(int(a), int(b) - 1) for a, b in zip(change[::2], change[1::2], strict=True)]


def _stations(surface: _Surface, radius: float, allowance: float, woc: float, inset: float = 0.0) -> list[float]:
    """Z of the lines across the bar: each bay from wall to wall (``inset``
    more off each wall) no more than ``woc`` apart, each rib's width covered."""
    out: list[float] = []
    for index, (a, b) in enumerate(surface.ribs):
        lo = a + radius + inset if index == 0 else a - radius + min(2 * radius, b - a)
        hi = b - radius - inset if index == 2 else b + radius - min(2 * radius, b - a)
        if index == 1:
            lo = hi = (a + b) / 2
        lo, hi = min(lo, hi), max(lo, hi)
        n = math.ceil((hi - lo) / woc - 1e-9)
        out += [lo + (hi - lo) * k / n for k in range(n + 1)] if n else [(lo + hi) / 2]
    for a, b in surface.bays:
        lo, hi = a + radius + allowance + inset, b - radius - allowance - inset
        n = max(1, math.ceil((hi - lo) / woc - 1e-9))
        out += [lo + (hi - lo) * k / n for k in range(n + 1)]
    out = sorted(out)
    # Between a rib's lines and a bay's: no gap wider than ``woc`` either,
    # so the corners beside a rib's end are reached.
    filled = out[:1]
    for z in out[1:]:
        n = math.ceil((z - filled[-1]) / woc - 1e-9)
        filled += [filled[-1] + (z - filled[-1]) * k / n for k in range(1, n + 1)] if n > 1 else [z]
    return filled


def _clear_segment(ok: Any, xs: Any, zs: Any, a: tuple[float, float], b: tuple[float, float]) -> bool:
    n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (MASK_MM / 2)) + 1)
    i = np.rint((np.linspace(a[0], b[0], n) - xs[0]) / MASK_MM).astype(int)
    k = np.rint((np.linspace(a[1], b[1], n) - zs[0]) / MASK_MM).astype(int)
    if i.min() < 0 or k.min() < 0 or i.max() >= len(xs) or k.max() >= len(zs):
        return False
    return bool(ok[i, k].all())


def _lines(
    surface: _Surface, grid: tuple[Any, Any, Any], level: float, radius: float, allowance: float,
    stations: list[float], need: Any = None,
) -> tuple[Any, list[tuple[int, float, float, bool, bool]]]:
    """The lines along x a flat cutter takes at ``level``: (station index,
    x0, x1, open at x0, open at x1); an end is open where the whole cutter
    is off the stock. ``need`` keeps only the cells worth cutting."""
    xs, zs, height = grid
    g = surface.g
    ok = _allowed(height, level, radius, allowance)
    lines = []
    for index, z in enumerate(stations):
        k = int(round((z - zs[0]) / MASK_MM))
        column = ok[:, k]
        if need is not None:
            column = column & need[:, k]
        for i0, i1 in _runs(column):
            if (i1 - i0) * MASK_MM < 1.0:
                continue
            x0, x1 = float(xs[i0]), float(xs[i1])
            lines.append((index, x0, x1, x0 <= g["stock_x"][0] - radius, x1 >= g["stock_x"][1] + radius))
    return ok, lines


def _link_lines(
    path: _Path, grid: tuple[Any, Any, Any], ok: Any, level: float, stations: list[float],
    lines: list[tuple[int, float, float, bool, bool]], skip_under: float,
) -> None:
    """Cut ``lines`` at ``level``: enter each chain at an open end, in air,
    and link to a line of the next station wherever the straight move
    between their ends is clear; never plunge."""
    xs, zs, _ = grid
    todo = list(lines)
    done: list[tuple[int, float, float, bool, bool]] = []

    def ends(line: tuple[int, float, float, bool, bool]) -> tuple[tuple[float, float], tuple[float, float]]:
        return (line[1], stations[line[0]]), (line[2], stations[line[0]])

    def run(line: tuple[int, float, float, bool, bool], start: int) -> None:
        todo.remove(line)
        done.append(line)
        far = ends(line)[1 - start]
        path.cut(far[0], far[1])

    def linked(here: tuple[float, float], index: int, pool: Any) -> tuple[Any, int] | None:
        best = None
        for line in pool:
            if abs(line[0] - index) != 1:
                continue
            for start, end in enumerate(ends(line)):
                if _clear_segment(ok, xs, zs, here, end):
                    d = math.hypot(end[0] - here[0], end[1] - here[1])
                    if best is None or d < best[0]:
                        best = (d, line, start)
        return None if best is None else (best[1], best[2])

    while todo:
        line = next((ln for ln in todo if ln[3] or ln[4]), None)
        if line is not None:
            start = 0 if line[3] else 1
            first = ends(line)[start]
            path.enter(first[0], first[1], level)
        else:
            # A closed pocket: back along lines already cut, from an open
            # end, to the nearest line that links to it.
            route = None
            trails = [
                [ends(old)[0 if old[3] else 1], ends(old)[1 if old[3] else 0], old]
                for old in done if old[3] or old[4]
            ]
            seen = {id(trail[-1]) for trail in trails}
            while trails and route is None:
                trail = trails.pop(0)
                old = trail[-1]
                for turn in ends(old):
                    points = trail[:-1] + ([turn] if turn != trail[-2] else [])
                    hit = linked(turn, old[0], todo)
                    if hit is not None:
                        route = (points, hit)
                        break
                    for other in done:
                        if id(other) in seen or abs(other[0] - old[0]) != 1:
                            continue
                        for k, end in enumerate(ends(other)):
                            if _clear_segment(ok, xs, zs, turn, end):
                                seen.add(id(other))
                                trails.append(points + [end, ends(other)[1 - k], other])
                                break
            if route is None:
                # A pocket shorter than the cutter's radius that nothing
                # reaches is left to the finishing cutter.
                short = [ln for ln in todo if ln[2] - ln[1] < skip_under]
                if not short:
                    raise ValueError(f"level {level:.3f}: {len(todo)} lines cannot be reached without a plunge")
                for ln in short:
                    todo.remove(ln)
                continue
            path.enter(route[0][0][0], route[0][0][1], level)
            for point in route[0][1:]:
                path.cut(point[0], point[1])
            line, start = route[1]
            first = ends(line)[start]
            path.cut(first[0], first[1])
        while True:
            run(line, start)
            assert path.at is not None
            hit = linked((path.at[0], path.at[1]), line[0], todo)
            if hit is None:
                break
            line, start = hit
            first = ends(line)[start]
            path.cut(first[0], first[1])
    path.retract()


def _hug(surface: _Surface, bay: tuple[float, float], side: float, level: float, radius: float, allowance: float) -> Any:
    """The line along a bay at ``level`` beside the cylinder, ``side`` = ±1
    its X side: [(x, z)], the cutter ``allowance`` off the cylinder and the
    rib walls at each end."""
    reach = radius + allowance
    z = np.arange(bay[0] + reach, bay[1] - reach + PATH_MM / 2, PATH_MM)
    z = np.append(z[z < bay[1] - reach - 1e-6], bay[1] - reach)
    dz = np.linspace(-reach, reach, 241)
    near = np.clip(z[:, None] + dz[None, :], bay[0] + 1e-9, bay[1] - 1e-9)
    rho = surface.cyl_radius(near)
    edge = np.sqrt(np.clip(rho * rho - level * level, 0.0, None))
    x = np.max(edge + np.sqrt(np.clip(reach * reach - (near - z[:, None]) ** 2, 0.0, None)), axis=1)
    return _thin(np.column_stack((side * x, z)))


def _rough(surface: _Surface, s: dict[str, Any]) -> _Path:
    """The 1/2 in end mill: lines across the bar level by level down to the
    faces, then down past the mid-plane outside the outline; then the finer
    levels along the cylinder and over the ribs."""
    g = surface.g
    radius, allowance = s["rough_dia"] / 2, s["allowance"]
    grid = _grid(surface, radius + 2.0)
    # The mask reads a line's clearance to within a cell and a half.
    stations = _stations(surface, radius, allowance, s["rough_woc"], 1.6 * MASK_MM)
    path = _Path(g["top"], s["clear"])
    floor = g["half_t"] + allowance
    for level in s["rough_levels"]:
        ok, lines = _lines(surface, grid, level, radius, allowance, stations)
        _link_lines(path, grid, ok, level, stations, lines, radius)
        if level < g["half_t"]:
            # Along the web's edge, so the lines' ends leave an even allowance.
            reach = radius + allowance
            z = np.arange(surface.bays[0][0] + reach, surface.bays[1][1] - reach + PATH_MM / 2, PATH_MM)
            dz = np.linspace(-reach, reach, 241)
            x = np.min(
                surface.outline_x(z[:, None] + dz[None, :], g["half_t"])
                - np.sqrt(np.clip(reach**2 - dz[None, :] ** 2, 0.0, None)),
                axis=1,
            )
            line = _thin(np.column_stack((x, z)))
            off = g["stock_x"][0] - radius - 1.0
            path.enter(off, float(line[0][1]), level)
            path.follow(line)
            path.cut(off, float(line[-1][1]))
    path.retract()
    # Finer levels: one line along each side of the cylinder in each bay,
    # entered sideways from over the face, and one line over each rib.
    rib_stations = [k for k, z in enumerate(stations) if any(a <= z <= b for a, b in surface.ribs)]
    # Lines a full cutter and allowance off every rib: cut at every level.
    bay_stations = [
        z for z in stations
        if any(a + radius + allowance <= z <= b - radius - allowance for a, b in surface.bays)
    ]
    for level in s["fine_levels"]:
        for bay in surface.bays:
            for side in (1.0, -1.0):
                line = _hug(surface, bay, side, level - allowance, radius, allowance + 1.6 * MASK_MM)
                lead = side * (math.sqrt(g["crest_r"] ** 2 - floor**2) + radius + allowance + 1.0)
                if abs(lead) <= abs(line[0][0]):
                    raise ValueError("the fine levels' entry is not clear of the cylinder")
                path.enter(lead, float(line[0][1]), level)
                path.follow(line)
                path.cut(lead, float(line[-1][1]))
        ok, lines = _lines(surface, grid, level, radius, allowance, stations)
        xs, zs, _ = grid
        for index, x0, x1, open0, open1 in lines:
            if index not in rib_stations:
                continue
            z = stations[index]
            if open0 or open1:
                path.enter(x0 if open0 else x1, z, level)
                path.cut(x1 if open0 else x0, z)
                continue
            # Closed at both ends: in sideways from the bay beside the rib,
            # already cut below this level.
            middle = (x0 + x1) / 2
            beside = next(
                (zb for zb in sorted(bay_stations, key=lambda zb: abs(zb - z))[:2]
                 if _clear_segment(ok, xs, zs, (middle, zb), (middle, z))),
                None,
            )
            if beside is None:
                if x1 - x0 < radius:
                    continue
                raise ValueError(f"level {level:.3f}: the line over the rib at Z{z:.3f} cannot be reached")
            path.enter(middle, beside, level)
            path.cut(middle, z)
            path.cut(x0, z)
            path.cut(x1, z)
    path.retract()
    return path


def _disc(radius: float, rings: int = 16, spokes: int = 96) -> tuple[Any, Any]:
    rr = radius * np.sqrt((np.arange(rings) + 1.0) / rings)
    aa = np.arange(spokes) * math.tau / spokes
    dx = np.concatenate(([0.0], (rr[:, None] * np.cos(aa)[None, :]).ravel()))
    dz = np.concatenate(([0.0], (rr[:, None] * np.sin(aa)[None, :]).ravel()))
    return dx, dz


def _flat_height(surface: _Surface, x: Any, z: Any, radius: float) -> Any:
    """The lowest a flat cutter of ``radius`` may stand with its centre at
    each (x, z): the highest surface under it (the end blocks ignored)."""
    dx, dz = _disc(radius)
    h = surface(np.asarray(x)[:, None] + dx[None, :], np.asarray(z)[:, None] + dz[None, :])
    return np.max(np.where(np.isinf(h), AIR, h), axis=1)


def _finish(surface: _Surface, s: dict[str, Any]) -> _Path:
    """The 1/4 in end mill: the plate and web faces in lines across the bar
    (the rib walls on the way), the cylinder's foot in steps along each bay,
    round the boss, the boss's top, then the outline's walls level by level
    to just past the mid-plane."""
    g = surface.g
    radius, t2 = s["finish_dia"] / 2, g["half_t"]
    path = _Path(g["top"], s["clear"])
    # Faces: lines across the bar wherever the cutter stands on a face and
    # clears every wall, read from the surface itself (a wall end to .005).
    stations = _stations(surface, radius, 0.0, s["finish_woc"])
    dx, dz = _disc(radius * (1 - 1e-6))
    probe = np.arange(g["stock_x"][0] - radius, g["stock_x"][1] + radius, 0.1)
    exact = []
    for index, z in enumerate(stations):
        h = surface(probe[:, None] + dx[None, :], z + dz[None, :])
        h = np.where(np.isinf(h), AIR, h)
        clear = h.max(axis=1) <= t2 + 1e-6
        for i0, i1 in _runs(clear & (h == t2).any(axis=1)):
            if (i1 - i0) * 0.1 < 0.5:
                continue
            ends = []
            for i, step in ((i0, -1), (i1, 1)):
                if 0 <= i + step < len(probe) and not clear[i + step]:
                    fine = probe[i] + step * np.arange(0.0, 0.1, 0.005)
                    good = _flat_height(surface, fine, np.full(fine.shape, z), radius * (1 - 1e-6)) <= t2 + 1e-6
                    ends.append((float(fine[np.flatnonzero(good)[-1]]), False))
                else:
                    # Not a wall: run on past the roughing allowance, into air.
                    ends.append((float(probe[i]) + step * (s["allowance"] + 1.5), True))
            exact.append((index, ends[0][0], ends[1][0], ends[0][1], ends[1][1]))
    _link_faces(path, surface, exact, stations, t2, radius)
    # The cylinder's foot, in steps up to where the ball takes over.
    for bay in surface.bays:
        for side in (1.0, -1.0):
            for level in s["foot_levels"]:
                line = _hug(surface, bay, side, level, radius, 0.0)
                lead = float(line[0][0]) + side * 2.0
                # In from the bay's side of the rib wall's allowance.
                path.enter(lead, float(line[0][1]) + s["allowance"] + 1.0, level)
                path.cut(lead, float(line[0][1]))
                path.follow(line)
                path.cut(float(line[-1][0]) + side * 2.0, float(line[-1][1]))
    # Round the boss at the web's face, then its top.
    around = g["boss_r"] + radius
    circle = [
        (g["tip_x"] + around * math.cos(t), around * math.sin(t))
        for t in np.linspace(math.pi, -math.pi, 181)
    ]
    path.enter(circle[0][0] - 2.0, circle[0][1], t2)
    path.follow(circle)
    path.retract()
    rings = [g["boss_r"] - radius * 0.2 - k * radius * 1.2 for k in range(3)]
    rings = [r for r in rings if r > 0.3]
    path.enter(g["tip_x"] - g["boss_r"] - radius - 1.0, 0.0, g["boss_h"])
    for ring in rings:
        path.follow([(g["tip_x"] + ring * math.cos(t), ring * math.sin(t)) for t in np.linspace(math.pi, -math.pi, 73)])
    path.cut(g["tip_x"], 0.0)
    path.retract()
    # The outline: each half from the middle out to the end relief.
    stop = (g["z_minus"] - s["end_overrun"], g["z_plus"] + s["end_overrun"])
    for level in s["outline_levels"]:
        z = np.arange(stop[0], stop[1] + PATH_MM / 2, PATH_MM)
        dz = np.linspace(-radius, radius, 241)
        near = np.clip(z[:, None] + dz[None, :], surface.z0 + 1e-9, surface.z1 - 1e-9)
        x = np.min(surface.outline_x(near, level) - np.sqrt(np.clip(radius**2 - dz[None, :] ** 2, 0.0, None)), axis=1)
        middle = int(np.argmin(np.abs(z)))
        for part in (np.column_stack((x, z))[middle:], np.column_stack((x, z))[middle::-1]):
            line = _thin(part)
            path.enter(float(line[0][0]) - 2.0, float(line[0][1]), level)
            path.follow(line)
        edge = g["plate_w"] + radius
        for end in stop[::-1]:
            path.enter(edge + 2.0, 0.0, level)
            path.cut(edge, 0.0)
            path.cut(edge, end)
    path.retract()
    return path


def _link_faces(
    path: _Path, surface: _Surface, lines: list[tuple[int, float, float, bool, bool]], stations: list[float], level: float,
    radius: float,
) -> None:
    """Face lines, station by station on each X side: enter at an end that
    is in air (past the web's edge or the plate's), zigzag while the next
    station's line starts within reach; never plunge."""
    for side in (1.0, -1.0):
        chain = sorted((ln for ln in lines if side * (ln[1] + ln[2]) > 0), key=lambda ln: (ln[0], ln[1]))
        last: tuple[int, tuple[float, float]] | None = None
        for index, x0, x1, air0, air1 in chain:
            z = stations[index]
            ends = ((x0, air0), (x1, air1))
            start = None
            if last is not None and index - last[0] == 1:
                # Along the line just cut to over an end of this one, then
                # straight across to it, where no wall stands between.
                low, high = sorted(last[1])
                z_old = stations[last[0]]
                hop = np.linspace(0.0, 1.0, 41)
                for near in sorted((end[0] for end in ends), key=lambda x: abs(x - last[1][0])):
                    over = _flat_height(
                        surface, np.full(hop.shape, near), z_old + (z - z_old) * hop, radius * (1 - 1e-6),
                    )
                    if low - 1e-9 <= near <= high + 1e-9 and over.max() <= level + 1e-6:
                        path.cut(near, z_old)
                        start = near
                        path.cut(start, z)
                        break
                if start is None:
                    # Or straight across from an end of the line just cut
                    # into the middle of this one.
                    for old in last[1]:
                        over = _flat_height(
                            surface, np.full(hop.shape, old), z_old + (z - z_old) * hop, radius * (1 - 1e-6),
                        )
                        if x0 <= old <= x1 and over.max() <= level + 1e-6:
                            path.cut(old, z_old)
                            path.cut(old, z)
                            path.cut(x0, z)
                            start = x0
                            break
            if start is None:
                start = next((x for x, air in ends if air), None)
                if start is None:
                    raise ValueError(f"face line at Z{z:.3f} cannot be reached without a plunge")
                path.enter(start, z, level)
            end = x1 if start == x0 else x0
            path.cut(end, z)
            last = (index, (end, start))
        path.retract()


def _ball_height(
    surface: _Surface, x: Any, z: float, radius: float, span: tuple[float, float], fine: bool = False,
) -> Any:
    """Height of a ball's centre resting on the surface at each (x, ``z``),
    reading the surface between ``span``'s Z limits only (the walls there
    are the ball's to touch)."""
    dx, dz = _disc(radius, 48, 288) if fine else _disc(radius, 24, 72)
    cap = np.sqrt(np.clip(radius**2 - dx * dx - dz * dz, 0.0, None))
    zz = np.clip(z + dz, span[0] + 1e-9, span[1] - 1e-9)
    h = surface(np.asarray(x)[:, None] + dx[None, :], zz[None, :])
    return np.max(np.where(np.isinf(h), AIR, h) + cap[None, :], axis=1)


def _round(surface: _Surface, s: dict[str, Any]) -> _Path:
    """The 1/4 in ball end mill, in passes across the pivot axis: each bay's
    cylinder from foot to foot, the corner radius against each rib wall, and
    each rib's top. A pass stops where the ball meets a face, or, where the
    cylinder or a rib end stands free, ``ball_stop`` over the mid-plane."""
    g = surface.g
    radius, t2 = s["ball_dia"] / 2, g["half_t"]
    path = _Path(g["top"], s["clear"])
    reach = max(g["rib_reach"], g["crest_r"], -g["tip_x"]) + 2 * radius
    x = np.arange(-reach, reach + PATH_MM / 2, PATH_MM)
    zero = int(np.argmin(np.abs(x)))
    spans: list[tuple[tuple[float, float], float, float]] = []
    for a, b in surface.bays:
        spans.append(((a, b), a + radius, b - radius))
    for index, (a, b) in enumerate(surface.ribs):
        lo = a if index else g["z_minus"] - s["ball_overrun"]
        hi = b if index < 2 else g["z_plus"] + s["ball_overrun"]
        spans.append(((surface.z0, surface.z1), lo, hi))
    for span, lo, hi in sorted(spans, key=lambda item: item[1]):
        n = max(1, math.ceil((hi - lo) / s["ball_step"] - 1e-9))
        for z in (lo + (hi - lo) * k / n for k in range(n + 1)):
            # Near where a side arc runs into the cylinder the web's edge
            # passes under the ball: read the surface finer there.
            near = np.clip(z + np.linspace(-radius, radius, 9), surface.bays[0][0], surface.bays[1][1])
            edge = surface.side_x(near)
            fine = bool(np.any(np.isfinite(edge) & (edge > -(g["cyl_r"] + 2 * s["ball_dia"]))))
            centre = _ball_height(surface, x, z, radius, span)
            if fine:
                beside = (x < 0.0) & (x > -(g["cyl_r"] + 2 * s["ball_dia"]))
                centre[beside] = _ball_height(surface, x[beside], z, radius, span, True)
            under = surface(x, np.full(x.shape, min(max(z, span[0] + 1e-9), span[1] - 1e-9)))
            done = ((centre <= t2 + radius + 1e-4) & np.isclose(under, t2)) | (centre <= s["ball_stop"] + radius)
            first = zero - int(np.argmax(done[zero::-1])) if done[zero::-1].any() else 0
            last = zero + int(np.argmax(done[zero:])) if done[zero:].any() else len(x) - 1
            # Not the sample past a free end, where nothing holds the ball.
            while first < zero and centre[first] < s["ball_stop"] + radius - 0.5:
                first += 1
            while last > zero and centre[last] < s["ball_stop"] + radius - 0.5:
                last -= 1
            if centre[zero] - radius < t2 + 1e-6 or last - first < 3:
                continue
            line = _thin(np.column_stack((x[first:last + 1], np.full(last + 1 - first, z), centre[first:last + 1] - radius)))
            # Every pass from its +X end, over the finished plate face.
            line = line[::-1]
            # In from a ball's radius out, clear of the stock on a rib's end.
            path.enter(float(line[0][0]) + radius + 0.3, z, float(line[0][2]) + 0.5)
            path.follow(line)
            path.cut(float(line[-1][0]) - 0.5, z, float(line[-1][2]) + 0.5)
    path.retract()
    return path

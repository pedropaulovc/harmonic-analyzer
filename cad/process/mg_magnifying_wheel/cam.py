"""FreeCAD CAM recipe for MHA-MG-05, the magnifying wheel.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The wheel's sizes come
from the feature export (the hub, the rim, the spokes and their fillets, TIE 1
and its counter-drill, TIE 2's clock); the spot, the drills' runs, the window
levels and stepover and the feeds from ``plan.toml`` ``[parameters]`` and
``milling_cuts``; the drills' and the end mill's diameters and the speeds
from the shop (``shop/``). Every path is written here (``rt.custom``): lines
and arcs a recipe can state exactly. Typed here, because no record carries
them: the #2 centre drill's catalogue geometry, the twist drills' 118° point,
the approach, safe and clearance heights, the spokes' sketch stations (the
export gives their widths, not where along the spoke each is taken) and the
machine's Z top for the stop file.

Route (plan text in ``plan.toml``): the wheel is turned on the lathe in two
chuckings (no NC). Setup 4: it lies back down on the spoil plate, bonded
under the hub and the rim. mg-magnifying-wheel-01-windows spots TIE 1 on the
boss face, counter-drills it #50, drills it #60 through into the plate, then
mills the six windows out whole with the 3/16 end mill: per window three
levels of arcs about the wheel's axis from the window's middle outward (the
first arc of each level ramps down along itself, zigzag), then one pass round the
outline at full depth, counter-clockwise (climb). No slug is ever freed.
mg-magnifying-wheel-02-windows-again is that last section alone, the end
mill only: the spring pass Op 320 runs when a spoke measures wide.
mg-magnifying-wheel-03-clock-point is a stop file: it ends idle with the
centre drill over the rim's front face on TIE 2's clock line, so the
operator can jog Z down and mark the dot Setup 5 clocks the wheel by.
Setup 5: the wheel on edge in the vise, TIE 2's clock line straight up.
mg-magnifying-wheel-04-tie-2 drills #60 from the groove's bottom through the
rim into the window.

Work frames (G54). Setup 4, ``flat``: X0 Y0 the wheel's axis, Z0 the
spigot's face, the front up (Z the model's -Z), turned ``FLAT_TURN_DEG``
about the axis so the boss-face tie hole lies on +Y. Setup 5, ``edge``: Z0 the rim's top on TIE 2's clock line, Z
along that line outward, Y the model's +Z (the spigot toward the operator),
X0 the wheel's axis, Y0 the rim's mid-width.

Toolpath rules (owner rulings 2026-11-16): plunges at the cutting feed, real
G0 above the stock; the end mill enters each level down a ramp, never
straight. The 3/16 end mill is not on record as centre-cutting, so each
level's ramp zigzags along the window's middle arc in legs no steeper than
``RAMP_MAX_DEG`` (the flats' recipes, ch_pivot_shaft, ramp at about 2 deg
for the same reason), and its one straight feed down ends on the spokes' top
face, in air.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "mg_magnifying_wheel"
COMMENT = "MHA-MG-05 magnifying wheel"
WINDOWS = "mg-magnifying-wheel-01-windows"
AGAIN = "mg-magnifying-wheel-02-windows-again"
CLOCK = "mg-magnifying-wheel-03-clock-point"
TIE2 = "mg-magnifying-wheel-04-tie-2"
# Programs in order, each listing its operation keys, one section per group
# (a FreeCAD Job, or a manual section), joined at M6 tool changes.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    (
        "mg-magnifying-wheel-01-windows",
        (("tie1_spot",), ("tie1_counter",), ("tie1_drill",), ("windows",)),
    ),
    ("mg-magnifying-wheel-02-windows-again", (("windows_again",),)),
    ("mg-magnifying-wheel-03-clock-point", ("clock_point",)),
    ("mg-magnifying-wheel-04-tie-2", (("tie2_drill",),)),
)
# Each program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task on a vise setup whose parallels break it.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these.
CAM_TOOLS = ("spot", "drill-50", "drill-60", "em")
IN = 25.4
# ANSI #2 combined drill and countersink, 60° included, its pilot ground
# with a 118° point: the shop record names the tool, not its geometry.
CENTRE_DRILL = {
    "body_mm": 3 / 16 * IN,
    "pilot_mm": 5 / 64 * IN,
    "pilot_point_deg": 118.0,
    "point_deg": 60.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# Plunges and drill R planes start this far above the surface they enter.
SAFE_MM = 1.0
# Moves between cuts run this far above the spigot's face (Setup 4) or the
# rim's top (Setup 5).
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Steepest ramp the end mill takes into the spokes (see the module's rules).
RAMP_MAX_DEG = 2.0
# The flat frame is turned this far about the wheel's axis from the model's
# X: one spoke pitch, so the six windows fall where they did and the
# boss-face wire tie hole lands on the frame's +Y axis (within .001 in),
# toward the fixed jaw, in the plane of the Setup 4 picture's section across
# the jaws.
FLAT_TURN_DEG = 60.0
# The spokes' sketch: each spoke's root width is taken this far from the
# axis and its tip width this far (mg_magnifying_wheel_geom SPOKE_X0,
# SPOKE_X1: 1 mm inside the boss and 1 mm into the rim).
SPOKE_OVERLAP_MM = 1.0
# The stop file's first motion: G53 G0 to machine Z0, the homed top (owner,
# Pedro, 2026-11-21, cnc rulings record; as ch_pivot_bracket's tap stop).
MACHINE_Z_TOP_MM = 0.0
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# Points per window that the cleared check samples (a grid this far apart).
CLEARED_GRID_MM = 1.5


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
        match = re.fullmatch(r"\{\{process\.(\w+)\}\}", value)
        if not match:
            raise ValueError(f"{what}: expected a number or {{{{process.<name>}}}}")
        return float(plan["parameters"][match.group(1)])
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    """Field ``key`` of the plan's milling cut ``name``."""
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _setting(
    plan: dict[str, Any], shop: dict[str, Any], cut: str
) -> tuple[float, float]:
    """(rpm, mm/min) of the shop setting the operation holding ``cut`` names:
    its literal ``in/min`` feed, or its chip load times its flutes and rpm."""
    op, _record = _op_with_cut(plan, cut)
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    if "chip_load_mm_per_tooth" in record:
        return rpm, rpm * float(record["flutes"]) * float(
            record["chip_load_mm_per_tooth"]
        )
    match = re.fullmatch(r"([\d.]+) in/min", record["feed"])
    if not match:
        raise ValueError(f"setting {op['settings']}: feed {record['feed']!r}")
    return rpm, float(match.group(1)) * IN


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = float(plan["parameters"][key])
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _agree_in(plan: dict[str, Any], key: str, value_mm: float) -> None:
    """An inch plan parameter the recipe recomputes in millimetres."""
    stated = float(plan["parameters"][key]) * IN
    if not math.isclose(stated, value_mm, abs_tol=PLAN_TOL_MM):
        raise ValueError(
            f"process.{key} {stated / IN:g}, the recipe computes {value_mm / IN:.4f}"
        )


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _spot_depth(dia: float) -> float:
    """Depth at which the #2 centre drill's pilot point reaches ``dia``."""
    if not 0 < dia < CENTRE_DRILL["pilot_mm"]:
        raise ValueError(
            f"spot Ø{dia:.3f} is not on the pilot's point (under Ø{CENTRE_DRILL['pilot_mm']:.3f})"
        )
    return dia / 2 / math.tan(math.radians(CENTRE_DRILL["pilot_point_deg"] / 2))


def _plunge(xy: tuple[float, float], top: float, z: float) -> list[str]:
    """One feed from the R plane over ``top`` to ``z`` and a rapid out."""
    return [
        f"G0 Z{_r(CLEAR_MM):.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
        f"G0 Z{_r(CLEAR_MM):.3f}",
    ]


def _pecked(
    xy: tuple[float, float], top: float, start: float, tip: float, peck: float
) -> list[str]:
    """Drill from ``start`` to ``tip`` in pecks of ``peck``, each with a full
    retract to the R plane over ``top`` and a rapid back to just above the
    last peck. ``start`` below ``top`` is a hole another tool left open to
    there: the drill is fed down it the first time, not rapided."""
    r_plane = _r(top + SAFE_MM)
    depths = []
    depth = start
    while depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(_r(depth))
    depths.append(_r(tip))
    lines = [
        f"G0 Z{_r(CLEAR_MM):.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
    ]
    previous = None
    for z in depths:
        if previous is not None:
            lines += [f"G0 Z{r_plane:.3f}", f"G0 Z{_r(previous + PECK_REENTRY_MM):.3f}"]
        lines.append(f"G1 Z{z:.3f} F{{feed}}")
        previous = z
    return lines + [f"G0 Z{r_plane:.3f}", f"G0 Z{_r(CLEAR_MM):.3f}"]


def _band(feature: dict[str, Any], key: str) -> tuple[float, float]:
    low, high = feature[key]
    return float(low), float(high)


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The wheel as the route assumes it: on the model Z axis, the hub's back
    face at +z and the spigot's face at -z, the rim centred on z = 0; six
    spokes from the model's +X; TIE 1 along the axis from the boss face;
    TIE 2 radial at its clock."""
    f = features["features"]

    def plane(name: str) -> float:
        record = f[name]["plane"]
        if record["axis"] != "z":
            raise ValueError(f"{name}: expected a plane across the model's Z axis")
        return float(record["value"])

    back, spigot_face, boss_face = (
        plane("back_face"),
        plane("spigot_face"),
        plane("boss_face"),
    )
    rim_back, rim_front, web_back = (
        plane("rim_back_face"),
        plane("rim_front_face"),
        plane("spokes"),
    )
    if not spigot_face < boss_face < rim_front < web_back < rim_back < back:
        raise ValueError(
            "faces: expected spigot, boss face, rim front, spokes, rim back, back along +Z"
        )
    if not math.isclose(rim_back, -rim_front, abs_tol=1e-6):
        raise ValueError("rim: expected centred on the model's z = 0 plane")
    spokes = f["spokes"]
    web_front = web_back - float(spokes["thickness_nominal"])
    if int(spokes["count"]) != 6 or float(spokes["pitch_deg"]) != 60.0:
        raise ValueError("spokes: expected six at 60°")
    for name in ("rim", "boss", "spigot"):
        if f[name]["axis"] != [0.0, 0.0, 1.0] or f[name]["at"][:2] != [0.0, 0.0]:
            raise ValueError(f"{name}: expected on the model's Z axis")
    tie1, counter = f["tie1"], f["tie1_counter_drill"]
    for name, hole in (("tie1", tie1), ("tie1_counter_drill", counter)):
        if hole["axis"] != [0.0, 0.0, 1.0] or not math.isclose(
            float(hole["at"][2]), boss_face, abs_tol=1e-6
        ):
            raise ValueError(f"{name}: expected along +Z from the boss face")
    if tie1["at"][:2] != counter["at"][:2] or not tie1.get("thru"):
        raise ValueError("tie1: expected through, on its counter-drill's axis")
    tie2 = f["tie2"]
    if tie2["kind"] != "radial_hole":
        raise ValueError("tie2: expected a radial hole")
    return {
        "back": back,
        "spigot_face": spigot_face,
        "boss_face": boss_face,
        "rim_back": rim_back,
        "rim_front": rim_front,
        "web_back": web_back,
        "web_front": web_front,
        "rim_r": float(f["rim"]["nominal_dia"]) / 2,
        "rim_bore_r": float(f["rim_bore"]["nominal_dia"]) / 2,
        "boss_r": float(f["boss"]["nominal_dia"]) / 2,
        "spigot_r": float(f["spigot"]["dia_ref"]) / 2,
        "bore_r": float(f["bore"]["nominal_dia"]) / 2,
        "bore_ra_uin": round(float(f["bore"]["finish_ra"]) / 0.0254),
        "groove_bottom_r": float(f["groove"]["bottom_dia_nominal"]) / 2,
        "root": float(spokes["root_width_nominal"]),
        "tip": float(spokes["tip_width_nominal"]),
        "hub_fillet": float(f["hub_fillets"]["radius_nominal"]),
        "rim_fillet": float(f["rim_fillets"]["radius_nominal"]),
        "tie1_xy": (float(tie1["at"][0]), float(tie1["at"][1])),
        "tie1_dia": _band(tie1, "dia"),
        "counter_dia": _band(counter, "dia"),
        "counter_depth": _band(counter, "depth"),
        "tie2_dia": _band(tie2, "dia"),
        "tie2_clock_deg": float(tie2["clock_local_deg"]),
    }


class _Window:
    """One window between the spokes at ``60 k`` and ``60 (k + 1)`` degrees,
    in a frame whose spokes stand at multiples of 60°: its outline's
    elements and their inward offsets."""

    def __init__(self, g: dict[str, Any], k: int) -> None:
        self.hub, self.rim = g["boss_r"], g["rim_bore_r"]
        self.fh, self.fr = g["hub_fillet"], g["rim_fillet"]
        x0, x1 = self.hub - SPOKE_OVERLAP_MM, self.rim + SPOKE_OVERLAP_MM
        self.flanks = []
        for theta, side in (
            (math.radians(60 * k), 1),
            (math.radians(60 * (k + 1)), -1),
        ):
            c, s = math.cos(theta), math.sin(theta)
            p0 = (x0 * c - side * g["root"] / 2 * s, x0 * s + side * g["root"] / 2 * c)
            p1 = (x1 * c - side * g["tip"] / 2 * s, x1 * s + side * g["tip"] / 2 * c)
            length = math.dist(p0, p1)
            d = ((p1[0] - p0[0]) / length, (p1[1] - p0[1]) / length)
            n = (-side * d[1], side * d[0])  # into the window
            self.flanks.append((p0, d, n))
        self.centres = []  # hub a, rim a, rim b, hub b
        for (p, d, n), order in zip(self.flanks, ((0, 1), (1, 0)), strict=True):
            pair = [
                self._on_circle(
                    (p[0] + n[0] * self.fh, p[1] + n[1] * self.fh),
                    d,
                    self.hub + self.fh,
                ),
                self._on_circle(
                    (p[0] + n[0] * self.fr, p[1] + n[1] * self.fr),
                    d,
                    self.rim - self.fr,
                ),
            ]
            self.centres += [pair[i] for i in order]

    @staticmethod
    def _on_circle(
        p: tuple[float, float], d: tuple[float, float], radius: float
    ) -> tuple[float, float]:
        """The point of the line ``p + t d`` at ``radius`` from the axis, outward along ``d``."""
        b = p[0] * d[0] + p[1] * d[1]
        t = -b + math.sqrt(b * b - (p[0] ** 2 + p[1] ** 2 - radius * radius))
        return (p[0] + t * d[0], p[1] + t * d[1])

    def elements(self, off: float) -> list[dict[str, Any]]:
        """The outline offset inward by ``off``, counter-clockwise from the
        boss's fillet at the first spoke: ``start``, ``end``, and for an arc
        its ``centre`` and its turn (``G2`` or ``G3``)."""
        (_pa, _da, na), (_pb, _db, nb) = self.flanks
        ha, ra, rb, hb = self.centres

        def at(
            centre: tuple[float, float], direction: tuple[float, float], radius: float
        ) -> tuple[float, float]:
            norm = math.hypot(*direction)
            return (
                centre[0] + direction[0] / norm * radius,
                centre[1] + direction[1] / norm * radius,
            )

        fh, fr = self.fh - off, self.fr - off
        if fh <= 0 or fr <= 0:
            raise ValueError(f"an offset of {off:.3f} leaves no fillet")
        pts = [
            at(ha, (-ha[0], -ha[1]), fh),  # the boss arc's end at fillet a
            at(ha, (-na[0], -na[1]), fh),
            at(ra, (-na[0], -na[1]), fr),
            at(ra, ra, fr),
            at(rb, rb, fr),
            at(rb, (-nb[0], -nb[1]), fr),
            at(hb, (-nb[0], -nb[1]), fh),
            at(hb, (-hb[0], -hb[1]), fh),
        ]
        origin = (0.0, 0.0)
        return [
            {"start": pts[0], "end": pts[1], "centre": ha, "turn": "G3"},
            {"start": pts[1], "end": pts[2]},
            {"start": pts[2], "end": pts[3], "centre": ra, "turn": "G3"},
            {"start": pts[3], "end": pts[4], "centre": origin, "turn": "G3"},
            {"start": pts[4], "end": pts[5], "centre": rb, "turn": "G3"},
            {"start": pts[5], "end": pts[6]},
            {"start": pts[6], "end": pts[7], "centre": hb, "turn": "G3"},
            {"start": pts[7], "end": pts[0], "centre": origin, "turn": "G2"},
        ]

    def inside(self, p: tuple[float, float], off: float) -> bool:
        """``p`` lies ``off`` or more inside the outline (to a micron)."""
        eps = 1e-6
        rho = math.hypot(*p)
        if rho < self.hub + off - eps or rho > self.rim - off + eps:
            return False
        for (q, _d, n), (hub_c, rim_c) in zip(
            self.flanks, (self.centres[:2], self.centres[:1:-1]), strict=True
        ):
            if (p[0] - q[0]) * n[0] + (p[1] - q[1]) * n[1] < off - eps:
                return False
            # In a corner, past both tangent points, the fillet is the edge.
            for centre, radius, outward in (
                (hub_c, self.fh, -1.0),
                (rim_c, self.fr, 1.0),
            ):
                v = (p[0] - centre[0], p[1] - centre[1])
                along_n = v[0] * n[0] + v[1] * n[1]
                c_rho = math.hypot(*centre)
                along_r = outward * (v[0] * centre[0] + v[1] * centre[1]) / c_rho
                if along_n < 0 and along_r > 0 and math.hypot(*v) > radius - off + eps:
                    return False
        return True

    def arc_span(self, rho: float, off: float, k: int) -> tuple[float, float]:
        """The angles between which the circle ``rho`` about the axis lies
        ``off`` or more inside the outline."""
        low, high = math.radians(60 * k), math.radians(60 * (k + 1))
        mid = (low + high) / 2

        def edge(inner: float, outer: float) -> float:
            for _ in range(60):
                m = (inner + outer) / 2
                if self.inside((rho * math.cos(m), rho * math.sin(m)), off):
                    inner = m
                else:
                    outer = m
            return inner

        if not self.inside((rho * math.cos(mid), rho * math.sin(mid)), off):
            raise ValueError(f"no room for an arc at radius {rho:.3f}")
        return edge(mid, low), edge(mid, high)


def _arc(
    turn: str,
    start: tuple[float, float],
    end: tuple[float, float],
    centre: tuple[float, float],
    z: float | None = None,
) -> str:
    """A G2/G3 from the rounded ``start`` to ``end`` about ``centre``."""
    sx, sy = _r(start[0]), _r(start[1])
    word = f" Z{_r(z):.3f}" if z is not None else ""
    return f"{turn} X{_r(end[0]):.3f} Y{_r(end[1]):.3f}{word} I{_r(centre[0] - sx):.3f} J{_r(centre[1] - sy):.3f} F{{feed}}"


def _window_lines(
    window: _Window,
    k: int,
    radius: float,
    top: float,
    levels: list[float],
    stepover: float,
    finish: float,
) -> tuple[list[str], list[str], list[float]]:
    """One window milled out whole: per level, arcs about the axis from the
    middle one outward to the rim, then from the middle inward to the boss,
    the first ramping down along itself in zigzag legs, then the level's own
    outline ``finish`` inside the wall; then the outline once at the last
    level, counter-clockwise. Returns the lines, the spring pass's lines (the
    last outline alone, for a window already open) and the arcs' radii."""
    off = radius + finish
    low, high = window.hub + off, window.rim - off
    count = math.ceil((high - low) / stepover - 1e-9)
    radii = [low + (high - low) * i / count for i in range(count + 1)]
    mid = len(radii) // 2
    origin = (0.0, 0.0)

    def ends(rho: float) -> tuple[tuple[float, float], tuple[float, float]]:
        a0, a1 = window.arc_span(rho, off, k)
        return (rho * math.cos(a0), rho * math.sin(a0)), (
            rho * math.cos(a1),
            rho * math.sin(a1),
        )

    def traced(elements: list[dict[str, Any]]) -> list[str]:
        """An outline's elements from the rim arc's start, counter-clockwise."""
        out = []
        for element in elements[3:] + elements[:3]:
            if "centre" in element:
                out.append(
                    _arc(
                        element["turn"],
                        element["start"],
                        element["end"],
                        element["centre"],
                    )
                )
            else:
                end_xy = element["end"]
                out.append(f"G1 X{_r(end_xy[0]):.3f} Y{_r(end_xy[1]):.3f} F{{feed}}")
        return out

    first = ends(radii[mid])
    rim_low, _rim_high = ends(radii[-1])
    lines = [
        f"G0 Z{_r(CLEAR_MM):.3f}",
        f"G0 X{_r(first[0][0]):.3f} Y{_r(first[0][1]):.3f}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
        f"G1 Z{_r(top):.3f} F{{feed}}",
    ]
    span = window.arc_span(radii[mid], off, k)
    leg_drop = radii[mid] * (span[1] - span[0]) * math.tan(math.radians(RAMP_MAX_DEG))
    above = top
    for z in levels:
        # Down the middle arc in zigzag legs no steeper than RAMP_MAX_DEG,
        # then along it level, ending at its low-angle end.
        legs = math.ceil((above - z) / leg_drop - 1e-9)
        end = 0
        for leg in range(1, legs + 1):
            depth = above + (z - above) * leg / legs
            turn = "G3" if end == 0 else "G2"
            lines.append(_arc(turn, first[end], first[1 - end], origin, depth))
            end = 1 - end
        for _level_pass in range(2 - end):
            turn = "G3" if end == 0 else "G2"
            lines.append(_arc(turn, first[end], first[1 - end], origin))
            end = 1 - end
        above = z
        at_low = True  # the cutter stands at the arc's low-angle end
        for order in (range(mid + 1, len(radii)), range(mid - 1, -1, -1)):
            if order.start != mid + 1:
                # Back to the middle arc's end on this side, through cleared metal.
                here = first[0] if at_low else first[1]
                lines.append(f"G1 X{_r(here[0]):.3f} Y{_r(here[1]):.3f} F{{feed}}")
            for i in order:
                a, b = ends(radii[i])
                start, end = (a, b) if at_low else (b, a)
                lines.append(f"G1 X{_r(start[0]):.3f} Y{_r(start[1]):.3f} F{{feed}}")
                lines.append(_arc("G3" if at_low else "G2", start, end, origin))
                at_low = not at_low
        here = first[0] if at_low else first[1]
        lines.append(f"G1 X{_r(here[0]):.3f} Y{_r(here[1]):.3f} F{{feed}}")
        if not at_low:
            lines.append(_arc("G2", first[1], first[0], origin))
        # This level's outline, ``finish`` inside the wall: the arcs' ends and
        # their links leave wedges on the flanks and in the fillets, and the
        # finish pass must meet ``finish`` of metal all round, no more.
        lines.append(f"G1 X{_r(rim_low[0]):.3f} Y{_r(rim_low[1]):.3f} F{{feed}}")
        lines += _outline_pass(window, off, traced)
        lines.append(f"G1 X{_r(rim_low[0]):.3f} Y{_r(rim_low[1]):.3f} F{{feed}}")
        lines.append(f"G1 X{_r(first[0][0]):.3f} Y{_r(first[0][1]):.3f} F{{feed}}")
    # The outline at the last level: in to the rim arc's start, then round.
    lines.append(f"G1 X{_r(rim_low[0]):.3f} Y{_r(rim_low[1]):.3f} F{{feed}}")
    lines += _outline_pass(window, radius, traced)
    lines += [f"G0 Z{_r(top + SAFE_MM):.3f}", f"G0 Z{_r(CLEAR_MM):.3f}"]
    # The spring pass alone, for a window already milled out: down in the
    # open window ``finish`` inside its wall, then the same outline.
    again = [
        f"G0 Z{_r(CLEAR_MM):.3f}",
        f"G0 X{_r(rim_low[0]):.3f} Y{_r(rim_low[1]):.3f}",
        f"G0 Z{_r(top + SAFE_MM):.3f}",
        f"G1 Z{_r(levels[-1]):.3f} F{{feed}}",
        *_outline_pass(window, radius, traced),
        f"G0 Z{_r(top + SAFE_MM):.3f}",
        f"G0 Z{_r(CLEAR_MM):.3f}",
    ]
    return lines, again, radii


def _outline_pass(window: _Window, radius: float, traced: Any) -> list[str]:
    """The finish pass: onto the outline at the rim arc's start, then round."""
    outline = window.elements(radius)
    lead = (outline[3:] + outline[:3])[0]["start"]
    return [f"G1 X{_r(lead[0]):.3f} Y{_r(lead[1]):.3f} F{{feed}}", *traced(outline)]


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]

    # Setup 4's frame: Z0 the spigot's face, +Z up (the model's -Z).
    def z_flat(model_z: float) -> float:
        return g["spigot_face"] - model_z

    boss_face, hub_back = z_flat(g["boss_face"]), z_flat(g["back"])
    web_top, web_bottom = z_flat(g["web_front"]), z_flat(g["web_back"])
    rim_front, rim_back = z_flat(g["rim_front"]), z_flat(g["rim_back"])
    # Op 310's check measures each spoke halfway between the boss and the rim bore.
    hub_r, rim_r = g["boss_r"], g["rim_bore_r"]
    x0, x1 = hub_r - SPOKE_OVERLAP_MM, rim_r + SPOKE_OVERLAP_MM
    mid_width = g["root"] + (g["tip"] - g["root"]) * ((hub_r + rim_r) / 2 - x0) / (
        x1 - x0
    )
    if not math.isclose(float(p["spoke_mid_in"]) * IN, mid_width, abs_tol=0.127):
        raise ValueError(
            f"process.spoke_mid_in: the spokes are {mid_width / IN:.4f} wide at mid-length"
        )
    if not math.isclose(
        float(p["tie1_y_in"]) * IN, abs(g["tie1_xy"][1]), abs_tol=0.127
    ):
        raise ValueError(
            "process.tie1_y_in: not the drawing's TIE 1 offset from the bore"
        )
    if int(p["bore_ra_uin"]) != g["bore_ra_uin"]:
        raise ValueError(
            f"process.bore_ra_uin: the drawing's bore is Ra {g['bore_ra_uin']} uin"
        )
    _agree_in(plan, "front_floor_z_in", -web_top)
    _agree_in(plan, "front_recess_in", rim_front - web_top)

    # Tools: the drills inside their holes' bands, the spot under its drill.
    d50 = _shop_tool(plan, shop, "drill-50")["diameter_mm"]
    d60 = _shop_tool(plan, shop, "drill-60")["diameter_mm"]
    em = _shop_tool(plan, shop, "em")["diameter_mm"]
    for name, dia, band in (
        ("drill-50", d50, g["counter_dia"]),
        ("drill-60", d60, g["tie1_dia"]),
        ("drill-60", d60, g["tie2_dia"]),
    ):
        if not band[0] - 1e-6 <= dia <= band[1] + 1e-6:
            raise ValueError(f"{name} Ø{dia} is outside its hole band {band}")
    for cut, dia in (
        ("tie counter-drill", d50),
        ("tie drill", d60),
        ("tie 2 drill", d60),
        ("window slot", em),
        ("window clear", em),
        ("window finish", em),
    ):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not its tool's Ø{dia}")
    if (
        not math.isclose(
            _cut(plan, "tie spot", "cutter_dia_mm"), p["spot_dia_mm"], abs_tol=1e-6
        )
        or p["spot_dia_mm"] >= d50
    ):
        raise ValueError("'tie spot' is not process.spot_dia_mm, under its drill")

    # TIE 1, in the flat frame (the model's Y turned over).
    turn_c = math.cos(math.radians(FLAT_TURN_DEG))
    turn_s = math.sin(math.radians(FLAT_TURN_DEG))

    def flat_xy(x: float, y: float) -> tuple[float, float]:
        """Model (x, y) in the flat frame: the front up, turned FLAT_TURN_DEG."""
        return (_r(turn_c * x + turn_s * y), _r(turn_s * x - turn_c * y))

    tie1 = flat_xy(*g["tie1_xy"])
    if abs(tie1[0]) > 0.05 or tie1[1] <= g["spigot_r"]:
        raise ValueError("the boss-face tie hole is not on the flat frame's +Y axis")
    tie1_r = math.hypot(*tie1)
    if not g["spigot_r"] + CENTRE_DRILL["body_mm"] / 2 < tie1_r < g["boss_r"] - d50 / 2:
        raise ValueError("TIE 1 does not lie on the boss face clear of the spigot")
    spot_tip = boss_face - _spot_depth(p["spot_dia_mm"])
    _agree(plan, "spot_tip_mm", spot_tip)
    depth = g["counter_depth"]
    if not depth[0] - 1e-6 <= p["drill_50_full_mm"] <= depth[1] + 1e-6:
        raise ValueError(
            f"process.drill_50_full_mm {p['drill_50_full_mm']:g} is outside the counter-drill's depth {depth}"
        )
    counter_full = boss_face - p["drill_50_full_mm"]
    counter_tip = counter_full - _point(d50)
    _agree(plan, "drill_50_tip_mm", counter_tip)
    if counter_tip <= hub_back:
        raise ValueError("the #50's point leaves the hub")
    # The wheel seats on its rim's back face alone: the hub's back face
    # stands proud of it, over the bare plate.
    plate_top = rim_back - p["tape_stack_mm"]
    # Under the hub's own tape a pad of the CA fills what is left and carries
    # the hub under the drills; the hub must never seat before the rim does.
    hub_gap = hub_back - plate_top - p["tape_thickness_mm"]
    _agree(plan, "hub_gap_mm", hub_gap)
    if not 0.0 < hub_gap < 0.15:
        raise ValueError("the hub's tape does not stand just clear of the plate")
    tie1_tip = hub_back - p["drill_60_past_mm"] - _point(d60)
    _agree(plan, "drill_60_tip_mm", tie1_tip)
    if tie1_tip <= plate_top - p["plate_thickness_mm"]:
        raise ValueError("the #60 runs through the spoil plate")
    for name, hole_depth in (
        ("tie counter-drill", p["drill_50_full_mm"]),
        ("tie drill", counter_full - hub_back + p["drill_60_past_mm"]),
    ):
        stated = _resolve(
            plan,
            _op_with_cut(plan, name)[0]["hole_depth_mm"],
            f"'{name}' hole_depth_mm",
        )
        if not math.isclose(stated, hole_depth, abs_tol=PLAN_TOL_MM):
            raise ValueError(f"'{name}' hole_depth_mm is not {hole_depth:.3f}")
    for name, key in (
        ("tie counter-drill", "drill_50_peck_mm"),
        ("tie drill", "drill_60_peck_mm"),
        ("tie 2 drill", "tie2_peck_mm"),
    ):
        if _op_with_cut(plan, name)[0]["peck"] != {
            "step_mm": p[key],
            "retract": "full",
        }:
            raise ValueError(f"'{name}' peck is not process.{key} with full retract")

    # The windows: the end mill inside every fillet, its end in the gap the
    # back recess leaves over the plate.
    radius = em / 2
    if radius >= min(g["hub_fillet"], g["rim_fillet"]):
        raise ValueError("the end mill does not fit the spokes' fillets")
    bottom = p["window_bottom_mm"]
    _agree(plan, "window_bottom_mm", web_bottom - p["window_past_mm"])
    if bottom <= rim_back:
        raise ValueError("the end mill's end reaches the plate's level")
    level = p["window_level_mm"]
    count = round((web_top - bottom) / level)
    if count < 1 or not math.isclose(
        web_top - count * level, bottom, abs_tol=PLAN_TOL_MM
    ):
        raise ValueError("process.window_level_mm does not divide the windows' depth")
    levels = [_r(web_top - level * (i + 1)) for i in range(count)]
    levels[-1] = _r(bottom)
    for cut in ("window slot", "window clear"):
        if not math.isclose(_cut(plan, cut, "axial_doc_mm"), level, abs_tol=1e-6):
            raise ValueError(f"'{cut}' axial_doc_mm is not process.window_level_mm")
    if not math.isclose(
        _cut(plan, "window finish", "axial_doc_mm"),
        web_top - bottom,
        abs_tol=PLAN_TOL_MM,
    ):
        raise ValueError("'window finish' axial_doc_mm is not the windows' whole depth")
    if not math.isclose(
        _cut(plan, "window finish", "radial_woc_mm"),
        p["window_finish_mm"],
        abs_tol=1e-6,
    ):
        raise ValueError(
            "'window finish' radial_woc_mm is not process.window_finish_mm"
        )
    if not math.isclose(
        _cut(plan, "window clear", "radial_woc_mm"),
        p["window_stepover_mm"],
        abs_tol=1e-6,
    ):
        raise ValueError(
            "'window clear' radial_woc_mm is not process.window_stepover_mm"
        )
    windows = [_Window(g, k) for k in range(6)]
    window_lines: list[str] = []
    again_lines: list[str] = []
    radii: list[float] = []
    for k, window in enumerate(windows):
        lines, again, radii = _window_lines(
            window,
            k,
            radius,
            web_top,
            levels,
            p["window_stepover_mm"],
            p["window_finish_mm"],
        )
        window_lines += lines
        again_lines += again
    step = radii[1] - radii[0]
    if step > p["window_stepover_mm"] + 1e-9:
        raise ValueError("the arcs stand further apart than process.window_stepover_mm")

    # The taped hold: the rim's back face alone.
    area = math.pi * (g["rim_r"] ** 2 - g["rim_bore_r"] ** 2)
    if not math.isclose(p["bond_area_mm2"], area, abs_tol=0.5):
        raise ValueError(
            f"process.bond_area_mm2 {p['bond_area_mm2']:g}, the recipe computes {area:.1f}"
        )

    # Each tool's least length out of the chuck or collet: the shortest that
    # keeps its nose CLEAR_MM over the spigot's face (Setup 4) or the rim's
    # top (Setup 5) with the tool's deepest tip in the work, up to the next
    # .01 in.
    def out_min(key: str, tip: float) -> None:
        need = math.ceil(round((CLEAR_MM - tip) / IN * 100, 6)) / 100
        if not math.isclose(p[key], need, abs_tol=1e-9):
            raise ValueError(
                f"process.{key} {p[key]:g}: the shortest that keeps the nose {CLEAR_MM:g} mm clear is {need:.2f}"
            )

    # Setup 5's frame: Z0 the rim's top on TIE 2's clock line.
    groove = g["rim_r"] - g["groove_bottom_r"]
    wall = g["groove_bottom_r"] - g["rim_bore_r"]
    _agree(plan, "groove_depth_mm", groove)
    _agree(plan, "tie2_wall_mm", wall)
    tie2_tip = -(groove + wall + p["tie2_past_mm"] + _point(d60))
    _agree(plan, "tie2_tip_mm", tie2_tip)
    stated = _resolve(
        plan,
        _op_with_cut(plan, "tie 2 drill")[0]["hole_depth_mm"],
        "'tie 2 drill' hole_depth_mm",
    )
    if not math.isclose(stated, wall + p["tie2_past_mm"], abs_tol=PLAN_TOL_MM):
        raise ValueError(
            f"'tie 2 drill' hole_depth_mm is not {wall + p['tie2_past_mm']:.3f}"
        )
    clock = math.radians(g["tie2_clock_deg"])
    # The drill breaks out between two spokes, clear of both.
    k2 = int(g["tie2_clock_deg"] // 60) % 6
    exit_xy = (g["rim_bore_r"] * math.cos(clock), g["rim_bore_r"] * math.sin(clock))
    low, high = windows[k2].arc_span(g["rim_bore_r"] - g["rim_fillet"], 0.0, k2)
    if not low < clock % (2 * math.pi) < high or math.hypot(*exit_xy) <= 0:
        raise ValueError("TIE 2 does not break out into a window")
    # Setup 5: the four 1-2-3 blocks stand clear of the boss and support the
    # rim to within the shop's 1 in screen of its top; X0 is probed over them.
    _agree_in(plan, "support_below_top_in", 2 * g["rim_r"] - p["block_height_mm"])
    if p["support_below_top_in"] > 1.0:
        raise ValueError("the blocks leave TIE 2 more than 1 in past its support")
    if p["block_from_axis_in"] * IN <= g["boss_r"] + 2.0:
        raise ValueError("the blocks do not clear the boss")
    if (
        not 2.0
        < p["rim_probe_below_in"] * IN
        < 2 * g["rim_r"] - p["block_height_mm"] - 5.0
    ):
        raise ValueError("the X0 touches are not on the rim over the blocks")
    for key, tip in (
        ("spot_out_min_in", spot_tip),
        ("drill_50_out_min_in", counter_tip),
        ("drill_60_out_min_in", tie1_tip),
        ("em_out_min_in", bottom),
        ("tie2_out_min_in", tie2_tip),
    ):
        out_min(key, tip)

    # The dot: on the rim's front face, on TIE 2's clock line in the flat frame.
    dot_r = p["dot_radius_in"] * IN
    if not g["rim_bore_r"] + 1.0 < dot_r < g["rim_r"] - 1.0:
        raise ValueError("process.dot_radius_in is not on the rim's front face")
    dot = flat_xy(dot_r * math.cos(clock), dot_r * math.sin(clock))
    _agree_in(plan, "dot_below_top_in", g["rim_r"] - dot_r)
    # The Z touch lies on the spigot's face between the bore and the edge.
    ball = _shop_tool(plan, shop, "probe")["diameter_mm"]
    touch = p["z_touch_x_in"] * IN
    if not g["bore_r"] + ball / 4 < touch < g["spigot_r"] - ball / 4:
        raise ValueError("the Z touch is off the spigot's face")

    cuts = ("tie spot", "tie counter-drill", "tie drill", "window slot", "tie 2 drill")
    speeds = {
        name: _setting(plan, shop, name)
        for name in (*cuts, "window clear", "window finish")
    }
    for name, key in (
        ("tie spot", "spot_feed_per_min_mm"),
        ("tie counter-drill", "drill_50_feed_per_min_mm"),
        ("tie drill", "drill_60_feed_per_min_mm"),
        ("tie 2 drill", "drill_60_feed_per_min_mm"),
        ("window slot", "em_feed_per_min_mm"),
    ):
        if not math.isclose(speeds[name][1], p[key], abs_tol=1e-3):
            raise ValueError(f"'{name}' feed is not process.{key}")
        _record_op, record_cut = _op_with_cut(plan, name)
        for field, expected in (
            ("rpm", speeds[name][0]),
            ("feed_mm_min", speeds[name][1]),
        ):
            if field in record_cut and not math.isclose(
                _cut(plan, name, field), expected, abs_tol=1e-3
            ):
                raise ValueError(f"'{name}' {field} is not its setting's {expected:g}")

    names = {t["id"]: t["name"] for t in plan["tools"]}
    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # Frames (model point q -> axes · (q - origin)).
    c, s = math.cos(clock), math.sin(clock)
    frames = {
        "flat": {
            "origin": [0.0, 0.0, g["spigot_face"]],
            "axes": [[turn_c, turn_s, 0], [turn_s, -turn_c, 0], [0, 0, -1]],
        },
        "edge": {
            "origin": [g["rim_r"] * c, g["rim_r"] * s, 0.0],
            "axes": [[-s, c, 0], [0, 0, 1], [c, s, 0]],
        },
    }
    rim = g["rim_r"]
    flat_stock = ((-rim, rim), (-rim, rim), (hub_back, 0.0))
    # On edge: Y the model's Z, from the spigot's face to the hub's back face.
    edge_stock = ((-rim, rim), (g["spigot_face"], g["back"]), (-2 * rim, 0.0))

    def section(
        tool: str,
        dia: float,
        shape: str,
        cut: str,
        tip: float | None,
        frame: str,
        stock: Any,
    ) -> dict[str, Any]:
        rpm, feed = speeds[cut]
        return {
            "tool": tool,
            "dia": dia,
            "shape": shape,
            "rpm": rpm,
            "feed": feed,
            "plunge": feed,
            "tip_angle": tip,
            "frame": frame,
            "stock": stock,
        }

    jobs = [
        {
            **section(
                "spot",
                CENTRE_DRILL["body_mm"],
                "drill",
                "tie spot",
                CENTRE_DRILL["point_deg"],
                "flat",
                flat_stock,
            ),
            "label": "tie 1 spot",
            "ops": [["tie1_spot", "spot TIE 1", _plunge(tie1, boss_face, spot_tip)]],
        },
        {
            **section(
                "drill-50",
                d50,
                "drill",
                "tie counter-drill",
                DRILL_POINT_DEG,
                "flat",
                flat_stock,
            ),
            "label": "tie 1 counter-drill",
            "ops": [
                [
                    "tie1_counter",
                    "counter-drill TIE 1 #50",
                    _pecked(
                        tie1, boss_face, boss_face, counter_tip, p["drill_50_peck_mm"]
                    ),
                ]
            ],
        },
        {
            **section(
                "drill-60",
                d60,
                "drill",
                "tie drill",
                DRILL_POINT_DEG,
                "flat",
                flat_stock,
            ),
            "label": "tie 1 drill",
            "ops": [
                [
                    "tie1_drill",
                    "drill TIE 1 #60 through",
                    _pecked(
                        tie1, boss_face, counter_full, tie1_tip, p["drill_60_peck_mm"]
                    ),
                ]
            ],
        },
        {
            **section("em", em, "endmill", "window slot", None, "flat", flat_stock),
            "label": "windows",
            "ops": [["windows", "mill the six windows", window_lines]],
        },
        {
            **section("em", em, "endmill", "window slot", None, "flat", flat_stock),
            "label": "windows again",
            "ops": [["windows_again", "the six windows' outlines again", again_lines]],
        },
        {
            **section(
                "drill-60",
                d60,
                "drill",
                "tie 2 drill",
                DRILL_POINT_DEG,
                "edge",
                edge_stock,
            ),
            "label": "tie 2 drill",
            "ops": [
                [
                    "tie2_drill",
                    "drill TIE 2 #60 through the rim",
                    _pecked((0.0, 0.0), 0.0, 0.0, tie2_tip, p["tie2_peck_mm"]),
                ]
            ],
        },
    ]
    manual = {
        "clock_point": {
            "tool": numbers["spot"],
            "label": names["spot"],
            "setting": "SPINDLE STAYS OFF. NEXT: MARK THE DOT ON THE RIM UNDER THE POINT",
            "gcode": [
                f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
                f"G0 X{dot[0]:.3f} Y{dot[1]:.3f}",
                "(THE POINT IS OVER THE RIM'S FRONT FACE ON TIE 2'S CLOCK LINE. JOG Z DOWN TO A PAPER'S"
                " THICKNESS OFF THE FACE, MARK A DOT UNDER THE POINT, JOG Z UP CLEAR)",
                "M30",
            ],
            "at": dot,
        }
    }

    # Keep-outs in the flat frame: the spigot and the boss, each below its top.
    spigot = {
        "name": "spigot",
        "centre": [0.0, 0.0],
        "radius": g["spigot_r"],
        "z_top": 0.0,
    }
    boss = {
        "name": "boss",
        "centre": [0.0, 0.0],
        "radius": g["boss_r"] - PLAN_TOL_MM,
        "z_top": _r(boss_face),
    }

    # The vise and what stands in it (cam_nc.verify holds the shop's
    # jaw-clearance floor over every shape named a jaw). Setup 4: the jaws
    # close on the spoil plate across Y. Setup 5: the jaws close on the four
    # 1-2-3 blocks, the blocks on the rim's two faces.
    vise = shop["workholding"]["vise-pm-6"]
    for key in ("jaw_height_mm", "jaw_width_mm"):
        if not math.isclose(p[f"vise_{key}"], vise[key], abs_tol=1e-6):
            raise ValueError(f"process.vise_{key} is not the shop's vise-pm-6 {key}")
    half_jaw = vise["jaw_width_mm"] / 2
    jaw_deep = 50.0  # each jaw drawn this far back from its face
    flat_bed = plate_top - p["plate_thickness_mm"] - p["plate_parallel_mm"]
    flat_jaw_top = _r(flat_bed + vise["jaw_height_mm"])
    half_plate = p["plate_length_in"] * IN / 2
    if half_plate - g["rim_r"] < 2 * radius:
        raise ValueError("the jaws stand within a cutter's width of the rim")

    def box(
        name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
    ) -> dict[str, Any]:
        return {
            "name": name,
            "x": [_r(x[0]), _r(x[1])],
            "y": [_r(y[0]), _r(y[1])],
            "z_top": z_top,
        }

    flat_jaws = [
        box(
            "fixed jaw",
            (-half_jaw, half_jaw),
            (half_plate, half_plate + jaw_deep),
            flat_jaw_top,
        ),
        box(
            "moving jaw",
            (-half_jaw, half_jaw),
            (-half_plate - jaw_deep, -half_plate),
            flat_jaw_top,
        ),
    ]
    half_rim = (rim_front - rim_back) / 2
    block_thick = 25.4
    block_wide = 50.8
    near = p["block_from_axis_in"] * IN
    edge_bed = -2 * g["rim_r"]
    block_top = _r(edge_bed + p["block_height_mm"])
    edge_jaw_top = _r(edge_bed + vise["jaw_height_mm"])
    edge_shapes = [
        box(
            "fixed jaw",
            (-half_jaw, half_jaw),
            (half_rim + block_thick, half_rim + block_thick + jaw_deep),
            edge_jaw_top,
        ),
        box(
            "moving jaw",
            (-half_jaw, half_jaw),
            (-half_rim - block_thick - jaw_deep, -half_rim - block_thick),
            edge_jaw_top,
        ),
    ] + [
        box(
            f"{'back' if side_y > 0 else 'front'} {'right' if side_x > 0 else 'left'} 1-2-3 block",
            tuple(sorted((side_x * near, side_x * (near + block_wide)))),
            tuple(sorted((side_y * half_rim, side_y * (half_rim + block_thick)))),
            block_top,
        )
        for side_x in (1, -1)
        for side_y in (1, -1)
    ]

    def hole_checks(
        top: float,
        bottom_z: float,
        tool_r: float,
        circles: list[dict[str, Any]],
        centre: list[float],
        boxes: list[dict[str, Any]],
    ) -> list[list[Any]]:
        checks: list[list[Any]] = [
            ["holes", {"centres": [centre], "z_bottom": _r(bottom_z)}],
            ["rapids_clear", {"z_top": _r(top), "open_holes": [centre]}],
            ["vertical_below_top", {"z_top": _r(top)}],
            ["air_feed", {"z_top": _r(top)}],
        ]
        checks.append(
            ["keep_out", {"radius": tool_r, "circles": circles, "boxes": boxes}]
        )
        return checks

    t = numbers
    expect: list[list[Any]] = [
        [
            WINDOWS,
            "tool_changes",
            {"z_top": 0.0, "tools": [t[k] for k in CAM_TOOLS], "loads_first": True},
        ],
        [WINDOWS, "spindle", {"rpm": [[speeds[cut][0]] for cut in cuts[:4]]}],
        [WINDOWS, "pauses", {"z_top": 0.0, "count": 0}],
        [WINDOWS, "depth", {"z_min": _r(tie1_tip)}],
    ]
    tie1_c = [tie1[0], tie1[1]]
    for k, (bottom_z, dia) in enumerate(
        ((spot_tip, CENTRE_DRILL["body_mm"]), (counter_tip, d50), (tie1_tip, d60))
    ):
        expect += [
            [f"{WINDOWS}@{k}", check, kwargs]
            for check, kwargs in hole_checks(
                boss_face, bottom_z, dia / 2, [spigot], tie1_c, flat_jaws
            )
        ]
    # The windows: nothing left standing at the last level, the boss and the
    # spigot missed, every rapid above the spokes.
    grid: list[list[float]] = []
    for k, window in enumerate(windows):
        steps = int(2 * g["rim_bore_r"] / CLEARED_GRID_MM)
        for i in range(steps + 1):
            for j in range(steps + 1):
                q = (
                    -g["rim_bore_r"] + i * CLEARED_GRID_MM,
                    -g["rim_bore_r"] + j * CLEARED_GRID_MM,
                )
                angle = math.atan2(q[1], q[0]) % (2 * math.pi)
                if math.radians(60 * k) < angle < math.radians(
                    60 * (k + 1)
                ) and window.inside(q, 0.05):
                    grid.append([_r(q[0]), _r(q[1])])
    expect += [
        [
            f"{WINDOWS}@3",
            "cleared",
            {"points": grid, "radius": radius, "z": _r(bottom)},
        ],
        [f"{WINDOWS}@3", "rapids_clear", {"z_top": _r(web_top)}],
        [f"{WINDOWS}@3", "air_feed", {"z_top": _r(web_top + SAFE_MM)}],
        [
            f"{WINDOWS}@3",
            "keep_out",
            {"radius": radius, "circles": [spigot, boss], "boxes": flat_jaws},
        ],
        [f"{WINDOWS}@3", "depth", {"z_min": _r(bottom)}],
        [
            AGAIN,
            "tool_changes",
            {"z_top": 0.0, "tools": [t["em"]], "loads_first": True},
        ],
        [AGAIN, "spindle", {"rpm": [[speeds["window slot"][0]]]}],
        [AGAIN, "pauses", {"z_top": 0.0, "count": 0}],
        [f"{AGAIN}@0", "rapids_clear", {"z_top": _r(web_top)}],
        [f"{AGAIN}@0", "air_feed", {"z_top": _r(web_top + SAFE_MM)}],
        [
            f"{AGAIN}@0",
            "keep_out",
            {"radius": radius, "circles": [spigot, boss], "boxes": flat_jaws},
        ],
        [f"{AGAIN}@0", "depth", {"z_min": _r(bottom)}],
        [
            CLOCK,
            "tap_stop",
            {"tool": t["spot"], "at": dot, "machine_top": MACHINE_Z_TOP_MM},
        ],
        [CLOCK, "air_feed", {"z_top": 0.0}],
        [
            TIE2,
            "tool_changes",
            {"z_top": 0.0, "tools": [t["drill-60"]], "loads_first": True},
        ],
        [TIE2, "spindle", {"rpm": [[speeds["tie 2 drill"][0]]]}],
        [TIE2, "pauses", {"z_top": 0.0, "count": 0}],
        [TIE2, "depth", {"z_min": _r(tie2_tip)}],
    ]
    expect += [
        [f"{TIE2}@0", check, kwargs]
        for check, kwargs in hole_checks(
            0.0, tie2_tip, d60 / 2, [], [0.0, 0.0], edge_shapes
        )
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
        "frames": frames,
        "names": names,
        "numbers": numbers,
        "jobs": jobs,
        "manual": manual,
        "expect": expect,
        "window_radii": radii,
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
            doc, f"Wheel {key}", ctx["step"], frame["origin"], frame["axes"]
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
            tip_angle=section.get("tip_angle"),
        )
        for key, label, lines in section["ops"]:
            ops[key] = rt.custom(target, tc, label, lines)
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}

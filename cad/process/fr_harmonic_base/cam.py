"""FreeCAD CAM recipe for MHA-FR-01, the harmonic base (a welded 1018 box).

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. Every path is written
here (``rt.custom``); each Job's model is its stock box, the frame the paths
are written in. The finished faces, outlines, holes, sockets and cross seats
come from the feature export; the as-cut and as-welded sizes, allowances,
levels, steps, block and band positions from ``plan.toml`` ``[parameters]``;
cutter diameters and the end mill's speed and chip load from the shop.
Typed here, because no record carries them: the #2 centre drill's catalogue
geometry, the jobber drills' 118° point, the safe and clamp heights, the lead
in beyond the welded ends and the chamfer mill's tip clearance.

Route (plan text in ``plan.toml``): the pieces are milled to size before
welding (files 01-05, each lying flat on 1-2-3 blocks): the plate's edges and
ends, the walls and ribs to height and length (the ribs' half-lap notches),
the end bars to length and width with their pocket share round the bosses and
lugs. The welded box is then roughed (06 deck down, 07/08 deck up in two
clampings A and B, .02 left), rested overnight and finished (09-12 deck up,
13 deck down), the cross-screw seats drilled on the angle plate (14) and the
four sockets bored in their transferred work offsets (15-18). Taps go by hand
under the tap guide (10, 11, 19).

Work frames (each program's G54 unless named):
- 01: X0 midway between the plate's ends, Y0 its near edge (+Y into it), Z0 its top.
- 02-04: X0 midway between the sawn ends, Y0 the far edge (the piece at -Y), Z0 its top.
- 05: X0 midway between the sawn ends, Y0 the outer face (the bar at -Y), Z0 the bar's top as it lies.
- 06, 13: deck down; X0 midway between the ends, Y0 the frame's middle (+Y to the back), Z0 the finished underside.
- 07-12: deck up; X0 midway between the ends, Y0 the frame's middle (07-08 symmetric; 09-12: X the model's -X, the W end on the right, +Y the model's +Z, the rear), Z0 the finished underside.
- 14: on the angle plate; X0 midway between the flange's ends, Y0 the underside (the part at -Y), Z0 the pad's face, up.
- 15-18: deck up; each socket's own G55-G58 (X0 Y0 its transferred centre, Z0 the finished underside).

Toolpath rules (owner rulings 2026-11-16; #3691): faces zigzag; every side
pass and outline cuts conventional (M3: the stock on the cutter's left);
plunges beside the stock at the cutting feed, real G0 above it; drills peck
with full retracts. The sockets' fit to MHA-FR-03's tube is found by trying it
after each finishing circle (M5, M0): the file is reset at the stop where the
tube slides in, so each socket is a file of its own.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "fr_harmonic_base"
COMMENT = "MHA-FR-01 harmonic base"
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("fr-harmonic-base-01-plate", (("plate",), ("plate_stop",), ("plate_near",))),
    ("fr-harmonic-base-02-wall", ("wall",)),
    ("fr-harmonic-base-03-long-rib", ("long_rib",)),
    ("fr-harmonic-base-04-cross-rib", ("cross_rib",)),
    ("fr-harmonic-base-05-end-bar", ("end_bar",)),
    ("fr-harmonic-base-06-under-rough", ("under_rough",)),
    ("fr-harmonic-base-07-top-rough-a", (("marks",), ("top_rough_a",))),
    ("fr-harmonic-base-08-top-rough-b", ("top_rough_b",)),
    ("fr-harmonic-base-09-top-finish-a", (("top_finish_a",), ("chamfer_a",), ("hole_spots",), ("b1_drill",), ("c_drill",))),
    ("fr-harmonic-base-10-b1-tap", (("tap_b1",),)),
    ("fr-harmonic-base-11-c-tap", (("tap_c1",),)),
    ("fr-harmonic-base-12-top-finish-b", (("top_finish_b",), ("chamfer_b",))),
    ("fr-harmonic-base-13-under-finish", (("under_finish",), ("under_chamfer",))),
    ("fr-harmonic-base-14-cross", (("spot_faces",), ("stub",), ("tap_drill",))),
    ("fr-harmonic-base-15-socket-a2", (("A2_bore",), ("A2_stop1",), ("A2_circle2",), ("A2_stop2",), ("A2_circle3",), ("A2_stop3",), ("A2_circle4",), ("A2_stop4",), ("A2_circle5",), ("A2_stop5",), ("A2_circle6",))),
    ("fr-harmonic-base-16-socket-a4", (("A4_bore",), ("A4_stop1",), ("A4_circle2",), ("A4_stop2",), ("A4_circle3",), ("A4_stop3",), ("A4_circle4",), ("A4_stop4",), ("A4_circle5",), ("A4_stop5",), ("A4_circle6",))),
    ("fr-harmonic-base-17-socket-a1", (("A1_bore",), ("A1_stop1",), ("A1_circle2",), ("A1_stop2",), ("A1_circle3",), ("A1_stop3",), ("A1_circle4",), ("A1_stop4",), ("A1_circle5",), ("A1_stop5",), ("A1_circle6",))),
    ("fr-harmonic-base-18-socket-a3", (("A3_bore",), ("A3_stop1",), ("A3_circle2",), ("A3_stop2",), ("A3_circle3",), ("A3_stop3",), ("A3_circle4",), ("A3_stop4",), ("A3_circle5",), ("A3_stop5",), ("A3_circle6",))),
    ("fr-harmonic-base-19-c2-tap", (("tap_c2",),)),
)
# Every program loads its own first tool: each runs in a setup of its own,
# and the taps' guide must set its length.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the saw, the hand tools, the collets and taps are not).
CAM_TOOLS = ("em-3-8", "spot", "drill-43", "drill-7", "chamfer", "spotface-em", "stub-4", "drill-21", "tap-guide")
IN = 25.4
# ANSI #2 combined drill and countersink, 60° included (catalogue sizes).
CENTRE_DRILL = {"body_mm": 3 / 16 * IN, "pilot_mm": 5 / 64 * IN, "pilot_length_mm": 5 / 64 * IN, "point_deg": 60.0}
DRILL_POINT_DEG = 118.0
# The R plane and every plunge start this far above the stock top.
SAFE_MM = 1.0
# Rapids across the work run this far above the stock top: over the step
# clamps' toes and nuts (LMS 1268 kit: toe and nut stand under 1-1/2 in
# above the work they hold).
CLAMP_RISE_MM = 1.5 * IN
# The end bar's share is cut from its open inner face: between its columns
# the end mill rises this far over the bar's top, under the clamps' toes'
# reach (they bear on the far inch, over the blocks).
SHARE_RISE_MM = 3.0
# Lead-ins start this far beyond the cutter's edge clear of the stock.
LEAD_MM = 1.0
# A cut whose shank runs beside a wall the flutes cut above it stands this
# much further off that wall: the shank is ground to the cutting diameter
# (cnc.toml cnc.shank-clearance: up to .001 a side proud of the flutes), so
# it clears the wall.
SHANK_STANDOFF_MM = 0.1016
# cam_nc's shank check reads the shank's air on cells this fine, over each
# end of the end bar and this much of the bar inside it.
SHANK_CELL_MM = 0.02
SHANK_BOX_MM = 20.0
# The chamfer mill's point runs this far outside the edge's wall (the 90°
# cone then meets the top at the leg plus this): its point never rubs the
# wall below the chamfer.
CHAMFER_TIP_MM = 0.5
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# Machine Z0 is the top of travel after homing (owner, 2026-11-21; the
# hand-tap files' first move).
MACHINE_Z_TOP_MM = 0.0
SOCKET_TAGS = ("A1", "A2", "A3", "A4")
# Each socket's work offset (the plan's G55-G58 from MHA-FR-02's record).
SOCKET_WCS = {"A1": "G55", "A2": "G56", "A3": "G57", "A4": "G58"}
# Finishing circles each socket gets: from the first size up in steps; the
# tube is tried after each but the last.
SOCKET_CIRCLES = 6


def _r(value: float) -> float:
    return round(value + 0.0, 4)


def _f(value: float) -> str:
    return f"{_r(value):.4f}"


def _levels(top: float, bottom: float, step_max: float) -> list[float]:
    """Equal levels from just under ``top`` down to ``bottom``, none deeper than ``step_max``."""
    n = max(1, math.ceil((top - bottom) / step_max - 1e-9))
    return [top - (top - bottom) * (k + 1) / n for k in range(n)]


def _steps(start: float, end: float, step_max: float) -> list[float]:
    """Equal stations from ``start`` (excluded) to ``end`` (included)."""
    n = max(1, math.ceil(abs(end - start) / step_max - 1e-9))
    return [start + (end - start) * (k + 1) / n for k in range(n)]


def _rows(lo: float, hi: float, step_max: float) -> list[float]:
    """Row stations from ``hi`` down to ``lo``, both included."""
    n = max(1, math.ceil((hi - lo) / step_max - 1e-9))
    return [hi - (hi - lo) * k / n for k in range(n + 1)]


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    stated = plan["parameters"][key]
    if abs(stated - value) > PLAN_TOL_MM:
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _y_extent(lines: list[str]) -> tuple[float, float]:
    """The lowest and highest Y a job's lines move to."""
    ys = [float(m) for line in lines for m in re.findall(r"\bY(-?[\d.]+)", line)]
    return min(ys), max(ys)


def _spot_depth(dia: float) -> float:
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(f"spot Ø{dia:.3f} is not between the pilot Ø{pilot:.3f} and the body Ø{body:.3f}")
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(math.radians(CENTRE_DRILL["point_deg"] / 2))


def _point(dia: float) -> float:
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


class Path:
    """G-code lines in millimetres, ``{feed}``/``{plunge}`` for the controller's feeds."""

    def __init__(self, clear: float, top: float) -> None:
        self.lines: list[str] = []
        self.clear = clear
        self.top = top
        self.z: float | None = None

    def up(self) -> None:
        if self.z is None or self.z < self.clear:
            self.lines.append(f"G0 Z{_f(self.clear)}")
            self.z = self.clear

    def rapid(self, x: float, y: float) -> None:
        self.up()
        self.lines.append(f"G0 X{_f(x)} Y{_f(y)}")

    def plunge(self, x: float, y: float, z: float, feed: str = "feed") -> None:
        """Down beside the stock (or into an open hole) at ``feed``."""
        self.rapid(x, y)
        self.lines.append(f"G0 Z{_f(self.top + SAFE_MM)}")
        self.lines.append(f"G1 Z{_f(z)} F{{{feed}}}")
        self.z = z

    def line(self, x: float, y: float, feed: str = "feed") -> None:
        self.lines.append(f"G1 X{_f(x)} Y{_f(y)} F{{{feed}}}")

    def arc_ccw(self, start: tuple[float, float], end: tuple[float, float], centre: tuple[float, float], z: float | None = None, cw: bool = False, feed: str = "feed") -> None:
        word = "G2" if cw else "G3"
        zword = f" Z{_f(z)}" if z is not None else ""
        self.lines.append(
            f"{word} X{_f(end[0])} Y{_f(end[1])}{zword} I{_f(centre[0] - start[0])} J{_f(centre[1] - start[1])} F{{{feed}}}"
        )
        if z is not None:
            self.z = z

    def drill(self, x: float, y: float, top: float, tip: float, peck: float | None) -> None:
        """A hole from its own top: one feed to ``tip``, or pecks with full retracts."""
        r_plane = top + SAFE_MM
        self.rapid(x, y)
        self.lines.append(f"G0 Z{_f(r_plane)}")
        depths = _steps(top, tip, peck) if peck else [tip]
        last = top
        for depth in depths:
            if last < top:
                self.lines.append(f"G0 Z{_f(last + 0.5)}")
            self.lines.append(f"G1 Z{_f(depth)} F{{feed}}")
            self.lines.append(f"G0 Z{_f(r_plane)}")
            last = depth
        self.z = r_plane
        self.up()


def _rrect_band(p: Path, hx: float, hy: float, rad: float, off: float, ymax: float, band: str, z: float, lead_x: float) -> None:
    """One level of a rounded rectangle's outline (half sizes ``hx``, ``hy``,
    corners ``rad``), the cutter centre ``off`` outside it, over band A (Y up
    to ``ymax``) or B (Y from ``-ymax``), counter-clockwise round the part
    (conventional): in from ``lead_x`` along the band's edge, out the same way."""
    o = off
    cx, cy = hx - rad, hy - rad
    if band == "A":
        p.plunge(-lead_x, ymax, z)
        p.line(-(hx + o), ymax)
        p.line(-(hx + o), -cy)
        p.arc_ccw((-(hx + o), -cy), (-cx, -(hy + o)), (-cx, -cy))
        p.line(cx, -(hy + o))
        p.arc_ccw((cx, -(hy + o)), (hx + o, -cy), (cx, -cy))
        p.line(hx + o, ymax)
        p.line(lead_x, ymax)
    else:
        p.plunge(lead_x, -ymax, z)
        p.line(hx + o, -ymax)
        p.line(hx + o, cy)
        p.arc_ccw((hx + o, cy), (cx, hy + o), (cx, cy))
        p.line(-cx, hy + o)
        p.arc_ccw((-cx, hy + o), (-(hx + o), cy), (-cx, cy))
        p.line(-(hx + o), -ymax)
        p.line(-lead_x, -ymax)
    p.up()


def _face(p: Path, x0: float, x1: float, rows: list[float], z: float) -> None:
    """Zigzag passes along X at ``rows``, stepping over beyond the ends."""
    p.plunge(x0, rows[0], z)
    here = x0
    for k, y in enumerate(rows):
        if k:
            p.line(here, y)
        here = x1 if here == x0 else x0
        p.line(here, y)
    p.up()


def _face_band(p: Path, x_out: float, x_in: float | None, y_lo: float, y_hi: float, step: float, z: float, mirror: bool) -> None:
    """Rows from ``y_hi`` to ``y_lo`` (or ``-y_hi`` to ``-y_lo`` when ``mirror``):
    full length ±``x_out``, or, with ``x_in``, each end from ±``x_out`` to ±``x_in``."""
    rows = _rows(y_lo, y_hi, step)
    if mirror:
        rows = [-y for y in rows]
    if x_in is None:
        _face(p, -x_out, x_out, rows, z)
    else:
        _face(p, -x_out, -x_in, rows, z)
        _face(p, x_out, x_in, rows, z)


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    f = features["features"]
    p = plan["parameters"]
    tools = {t["id"]: t for t in plan["tools"]}
    shop_tool = {tid: shop["tools"][t["ref"]] for tid, t in tools.items() if t["ref"] in shop["tools"]}
    names = {tid: t["name"] for tid, t in tools.items()}
    numbers = {t["id"]: n for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)}
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # The end mill: the shop's diameter and setting (rpm x flutes x chip load).
    d_em = shop_tool["em-3-8"]["diameter_mm"]
    r = d_em / 2
    _agree(plan, "em_dia_mm", d_em)
    setting = shop["settings"]["endmill-carbide-3fl-3-8-1018-cf"]
    em_rpm = float(setting["rpm"])
    em_feed = em_rpm * setting["flutes"] * setting["chip_load_mm_per_tooth"]
    _agree(plan, "em_feed_mm", em_feed)
    em_plunge = p["em_plunge_feed_mm"]

    # Finished geometry from the export (model frame: X along, Y up from the
    # underside, Z across, +Z the rear).
    def plane(name: str) -> float:
        return f[name]["plane"]["value"]

    deck = (plane("deck_east"), plane("deck_rear"), f["deck_corners"]["radius_nominal"])
    pad = (plane("pad_east"), plane("pad_rear"), f["pad_corners"]["radius_nominal"])
    flange = (plane("flange_east"), plane("flange_rear"), f["flange_corners"]["radius_nominal"])
    deck_top, land, flange_top = plane("deck_top"), plane("green_land"), plane("flange_top")
    pocket_depth = f["pocket"]["depth_nominal"]
    # Deck up (09-12, 15-19) the frame lies with its W end (model -X) on the
    # operator's right and its front (model -Z) toward them: machine X is
    # minus the model X, machine Y the model Z.
    holes = {f[k]["tag"]: (-f[k]["at"][0], f[k]["at"][2]) for k in ("seat_b1", "seat_c1", "seat_c2", "seat_c3", "seat_c4", "seat_c5")}
    sockets = {f[k]["tag"]: f[k] for k in ("socket_a1", "socket_a2", "socket_a3", "socket_a4")}
    for tag, key in (("C2", "c2"), ("C3", "c3"), ("C4", "c4"), ("C5", "c5")):
        _agree(plan, f"{key}_x_mm", -holes[tag][0])
    for tag, key in (("C2", "c2"), ("C3", "c3"), ("C5", "c5")):
        _agree(plan, f"{key}_y_mm", holes[tag][1])

    ff = p["finish_stock_mm"]
    ymax = p["band_overlap_mm"]
    lead = p["welded_x_mm"] / 2 + r + LEAD_MM  # beyond the welded ends
    jobs: list[dict[str, Any]] = []
    expect: list[list[Any]] = []
    manual: dict[str, Any] = {}

    def em_job(key: str, label: str, lines: list[str], stock: tuple) -> dict[str, Any]:
        return {"key": key, "tool": "em-3-8", "label": label, "lines": lines, "stock": stock, "shape": "endmill",
                "dia": d_em, "rpm": em_rpm, "feed": em_feed, "plunge": em_plunge, "flutes": 3}

    def standard(name: str, z_top: float, tools_called: list[str], rpms: list[list[float]], z_min: float, pauses: int = 0, **kw: Any) -> None:
        expect.extend([
            [name, "tool_changes", {"z_top": z_top, "tools": [numbers[t] for t in tools_called], "loads_first": True}],
            [name, "spindle", {"rpm": rpms}],
            [name, "pauses", {"z_top": z_top, "count": pauses, **kw}],
            [name, "depth", {"z_min": _r(z_min)}],
            [name, "air_feed", {"z_top": z_top}],
        ])

    # ---------------------------------------------------------- 01 plate
    plate_t = p["plate_thick_min_mm"] / 2 + p["plate_thick_max_mm"] / 2
    deep = -p["plate_finish_depth_mm"]
    _agree(plan, "plate_finish_depth_mm", plate_t + p["block_clear_mm"])
    raw_half = p["plate_cut_max_mm"] / 2
    rip, half, band = p["plate_rip_mm"], p["plate_half_length_mm"], p["plate_band_mm"]
    fw = p["finish_wall_mm"]
    pp = Path(CLAMP_RISE_MM, 0.0)
    levels = _levels(0.0, deep, p["plate_level_mm"] + 1e-6)
    for z in levels:
        for edge in _steps(0.0, rip - fw, p["rough_stepover_mm"]):
            pp.plunge(-raw_half - r - LEAD_MM, edge - r, z)
            pp.line(raw_half + r + LEAD_MM, edge - r)
            pp.up()
    pp.plunge(-raw_half - r - LEAD_MM, rip - r, deep)
    pp.line(raw_half + r + LEAD_MM, rip - r)
    pp.up()
    # The ends in two spans along Y, split at plate_end_split_mm: the far
    # span first, while the near clamps (toes over the near blocks) cross the
    # ends in front of it; then a stop while the operator moves those clamps
    # back over the far blocks, behind the span already cut; then the near
    # span. No clamp ever crosses an end where the cutter runs.
    split = p["plate_end_split_mm"]

    def ends(path: Path, y0: float, y1: float, first_in: str) -> None:
        rough = [(z, edge) for z in levels for edge in _steps(raw_half, half + fw, p["rough_stepover_mm"])]
        for z, edge in [*rough, (deep, half)]:
            path.plunge(edge + r, y0, z, feed=first_in)  # right end: +Y, the part on the left
            path.line(edge + r, y1)
            path.up()
            path.plunge(-edge - r, y1, z, feed="plunge")  # left end: -Y, in at the span's far end
            path.line(-edge - r, y0)
            path.up()

    ends(pp, split, band, "plunge")
    plate_stock = ((-raw_half, raw_half), (0.0, 12 * IN), (-plate_t, 0.0))
    jobs.append(em_job("plate", "plate edge and ends' far spans", pp.lines, plate_stock))
    manual["plate_stop"] = {
        "tool": numbers["em-3-8"],
        "label": names["em-3-8"],
        "setting": "SPINDLE STAYS OFF",
        "gcode": [
            f"G0 Z{_f(CLAMP_RISE_MM)}",
            "M5",
            "%msg PAUSE: SPINDLE STOPPED. MOVE THE TWO NEAR CLAMPS BACK, TOES OVER THE FAR BLOCKS: CYCLE START",
            "M0",
        ],
    }
    pn = Path(CLAMP_RISE_MM, 0.0)
    ends(pn, rip - r - LEAD_MM, split, "feed")
    jobs.append(em_job("plate_near", "plate ends' near spans", pn.lines, plate_stock))
    standard("fr-harmonic-base-01-plate", 0.0, ["em-3-8"], [[em_rpm]], deep, pauses=1, spindle_off=True)

    # ---------------------------------------------------------- 02-04 strips
    def strip(key: str, name: str, length: float, saw: float, width: float, height: float, thick: float,
              level: float, step: float, finish_levels: int, notch: tuple[float, float, float] | None) -> None:
        sp = Path(CLAMP_RISE_MM, 0.0)
        bottom = -(thick + p["block_clear_mm"])
        raw = saw / 2
        lv = _levels(0.0, bottom, level + 1e-6)
        fin = _levels(0.0, bottom, -bottom / finish_levels + 1e-6)
        x_far = raw + r + LEAD_MM
        for z in lv:  # the cut edge, along +X (the stock behind it on the left)
            for edge in _steps(-width, -height - fw, step):
                sp.plunge(-x_far, edge - r, z)
                sp.line(x_far, edge - r)
                sp.up()
        for z in fin:
            sp.plunge(-x_far, -height - r, z)
            sp.line(x_far, -height - r)
            sp.up()
        y_in, y_out = r + LEAD_MM, -height - r - LEAD_MM
        for z in lv:  # the ends, through: right +Y, left -Y
            for edge in _steps(raw, length / 2 + fw, step):
                sp.plunge(edge + r, y_out, z)
                sp.line(edge + r, y_in)
                sp.up()
                sp.plunge(-edge - r, y_in, z)
                sp.line(-edge - r, y_out)
                sp.up()
        for z in fin:
            sp.plunge(length / 2 + r, y_out, z)
            sp.line(length / 2 + r, y_in)
            sp.up()
            sp.plunge(-length / 2 - r, y_in, z)
            sp.line(-length / 2 - r, y_out)
            sp.up()
        if notch is not None:  # from the cut edge (+Y): a slot, then its other wall conventional
            nx, nw, nd = notch
            floor = -height + nd - r
            for z in lv:
                for x in (nx + (nw - d_em) / 2, nx - (nw - d_em) / 2):
                    sp.plunge(x, y_out, z)
                    sp.line(x, floor)
                    sp.up()
        jobs.append(em_job(key, key.replace("_", " "), sp.lines, ((-raw, raw), (-width, 0.0), (-thick, 0.0))))
        standard(name, 0.0, ["em-3-8"], [[em_rpm]], bottom)

    wall_t = (p["wall_thick_min_mm"] + p["wall_thick_max_mm"]) / 2
    wall_w = (p["wall_width_min_mm"] + p["wall_width_max_mm"]) / 2
    rib_t = (p["rib_thick_min_mm"] + p["rib_thick_max_mm"]) / 2
    rib_w = (p["rib_width_min_mm"] + p["rib_width_max_mm"]) / 2
    _agree(plan, "wall_finish_depth_mm", wall_t + p["block_clear_mm"])
    _agree(plan, "rib_finish_depth_mm", rib_t + p["block_clear_mm"])
    strip("wall", "fr-harmonic-base-02-wall", p["plate_length_mm"], p["wall_saw_mm"], wall_w, p["wall_height_mm"], wall_t,
          p["strip_level_mm"], p["strip_stepover_mm"], 1, None)
    strip("long_rib", "fr-harmonic-base-03-long-rib", p["long_rib_length_mm"], p["long_rib_saw_mm"], rib_w, p["rib_height_mm"], rib_t,
          p["rib_level_mm"], p["strip_stepover_mm"], 3, (p["long_rib_notch_x_mm"], p["notch_width_mm"], p["notch_depth_mm"]))
    strip("cross_rib", "fr-harmonic-base-04-cross-rib", p["cross_rib_length_mm"], p["cross_rib_saw_mm"], rib_w, p["rib_height_mm"], rib_t,
          p["rib_level_mm"], p["strip_stepover_mm"], 3, (p["cross_rib_notch_x_mm"], p["notch_width_mm"], p["notch_depth_mm"]))

    # ---------------------------------------------------------- 05 end bar
    bar_t = (p["bar_thick_min_mm"] + p["bar_thick_max_mm"]) / 2
    bar_w = (p["bar_width_min_mm"] + p["bar_width_max_mm"]) / 2
    bar_half = p["end_bar_length_mm"] / 2
    inner = -p["end_bar_width_mm"]
    bar_bottom = -(bar_t + p["block_clear_mm"])
    raw = p["end_bar_saw_mm"] / 2
    welded_end = p["welded_x_mm"] / 2
    bosses = [(sockets[t]["at"][2], -(welded_end - abs(sockets[t]["at"][0]))) for t in ("A1", "A2")]
    boss_r = f["socket_bosses"]["dia_nominal"] / 2
    share_half = p["end_bar_share_half_mm"]
    back = inner + p["end_bar_share_mm"]
    pocket_z, lug_z = -p["end_bar_pocket_mm"], -p["end_bar_lug_mm"]
    # Each lug runs from its inner corner (the export's near_x from the
    # flange's west end, near_y from its rear face) out to its boss and back
    # to the share's back wall; in the bar's frame X is the model's Z and Y
    # the model's X less the welded end's.
    lug = f["lugs"]
    lug_x_in = flange[1] - sum(lug["near_y"]) / 2
    lug_y_lo = -(welded_end - (flange[0] - sum(lug["near_x"]) / 2))
    _agree(plan, "end_bar_lug_mm", lug["bottom_nominal"] + p["weld_allow_mm"])
    bp = Path(CLAMP_RISE_MM, 0.0)
    # The bar is deeper than the end mill's flutes. A rough level below them
    # stands SHANK_STANDOFF_MM further off the walls, so the shank passes
    # clear of the walls the flutes cut above it. The finish runs in levels
    # no deeper than the flutes; the shank is as wide as the cutter, so each
    # level stands SHANK_STANDOFF_MM further off than the one above (whose
    # wall its shank passes): the lower band of each face is left that much
    # proud, inside the piece's band (cam_nc's shank check measures the air).
    loc = shop_tool["em-3-8"]["flute_length_mm"]
    blv = _levels(0.0, bar_bottom, p["rough_level_max_mm"] + 1e-6)
    x_far = raw + r + LEAD_MM
    y_out_in = -bar_w - r - LEAD_MM
    for z in blv:
        off = fw + (SHANK_STANDOFF_MM if z < -loc else 0.0)
        bp.plunge(-x_far, inner - off - r, z)
        bp.line(x_far, inner - off - r)
        bp.up()
        for edge in _steps(raw, bar_half + off, p["rough_stepover_mm"]):
            bp.plunge(edge + r, y_out_in, z)
            bp.line(edge + r, r + LEAD_MM)
            bp.up()
            bp.plunge(-edge - r, r + LEAD_MM, z)
            bp.line(-edge - r, y_out_in)
            bp.up()
    bar_fin = _levels(0.0, bar_bottom, loc)
    _agree(plan, "bar_finish_level_mm", -bar_bottom / len(bar_fin))
    proud = SHANK_STANDOFF_MM * (len(bar_fin) - 1)
    if p["end_bar_length_mm"] + 2 * proud > p["end_bar_length_max_mm"] or p["end_bar_width_mm"] + proud > p["end_bar_width_max_mm"]:
        raise ValueError(f"the end bar's lowest finish band, {proud:.4f} proud, leaves its length or width band")
    for k, z in enumerate(bar_fin):
        stand = SHANK_STANDOFF_MM * k
        bp.plunge(-x_far, inner - stand - r, z)
        bp.line(x_far, inner - stand - r)
        bp.up()
        bp.plunge(bar_half + stand + r, y_out_in, z)
        bp.line(bar_half + stand + r, r + LEAD_MM)
        bp.up()
        bp.plunge(-bar_half - stand - r, r + LEAD_MM, z)
        bp.line(-bar_half - stand - r, y_out_in)
        bp.up()

    bp.up()
    # The share's columns and contours run from the open inner face, clear of
    # the clamps (their toes over the far inch, their bodies past the far
    # face): their rapids need only clear the bar's top.
    outer = bp
    bp = Path(SHARE_RISE_MM, 0.0)
    e = r + fw

    def y_end(x: float, deep_level: bool, off: float) -> float:
        y = back - off
        for bx, by in bosses:
            big = boss_r + off
            if abs(x - bx) < big:
                y = min(y, by - math.sqrt(big * big - (x - bx) ** 2))
        if deep_level:
            ax = abs(x)
            if lug_x_in <= ax <= abs(bosses[0][0]):
                y = min(y, lug_y_lo - off)
            elif lug_x_in - off < ax < lug_x_in:
                y = min(y, lug_y_lo - math.sqrt(off * off - (lug_x_in - ax) ** 2))
        return y

    share_out = inner - r - LEAD_MM
    shallow = _levels(0.0, lug_z, p["rough_level_max_mm"] + 1e-6)
    deeper = _levels(lug_z, pocket_z, p["rough_level_max_mm"] + 1e-6)
    columns = _rows(-(share_half - e), share_half - e, p["rough_stepover_mm"])  # from +X stepping -X
    for z in shallow + deeper:
        for x in columns:
            top_y = y_end(x, z < lug_z - 1e-6, e)
            bp.plunge(x, share_out, z)
            bp.line(x, top_y)
            bp.up()
    # Finish: the walls, bosses and lugs in one pass at the lug top (shallow)
    # and one at the floor (deep), conventional.
    R = boss_r + r
    bxl, by = -abs(bosses[0][0]), bosses[0][1]
    wall_x = share_half - r
    back_y = back - r
    y1 = by - math.sqrt(R * R - (wall_x - abs(bxl)) ** 2)
    for z, deep_level in ((lug_z, False), (pocket_z, True)):
        bp.plunge(-wall_x, share_out, z)
        bp.line(-wall_x, y1)
        if deep_level:
            ly = lug_y_lo - r
            dx = math.sqrt(R * R - (ly - by) ** 2)
            bp.arc_ccw((-wall_x, y1), (bxl + dx, ly), (bxl, by))
            bp.line(-lug_x_in, ly)
            bp.arc_ccw((-lug_x_in, ly), (-lug_x_in + r, lug_y_lo), (-lug_x_in, lug_y_lo))
            bp.line(-lug_x_in + r, back_y)
            bp.line(lug_x_in - r, back_y)
            bp.line(lug_x_in - r, lug_y_lo)
            bp.arc_ccw((lug_x_in - r, lug_y_lo), (lug_x_in, ly), (lug_x_in, lug_y_lo))
            bp.line(-bxl - dx, ly)
            bp.arc_ccw((-bxl - dx, ly), (wall_x, y1), (-bxl, by))
        else:
            dx = math.sqrt(R * R - (back_y - by) ** 2)
            bp.arc_ccw((-wall_x, y1), (bxl + dx, back_y), (bxl, by))
            bp.line(-bxl - dx, back_y)
            bp.arc_ccw((-bxl - dx, back_y), (wall_x, y1), (-bxl, by))
        bp.line(wall_x, share_out)
        bp.up()
    bp.lines.append(f"G0 Z{_f(CLAMP_RISE_MM)}")
    outer.lines += bp.lines
    bp = outer
    bar_stock = ((-raw, raw), (-bar_w, 0.0), (-bar_t, 0.0))
    jobs.append(em_job("end_bar", "end bar", bp.lines, bar_stock))
    name = "fr-harmonic-base-05-end-bar"
    standard(name, 0.0, ["em-3-8"], [[em_rpm]], bar_bottom)
    # The bar is deeper than the end mill's flutes: no feed move meets more
    # stock above its end than the flutes reach (the shank cuts nothing),
    # and no plunge enters stock faster than the plunge feed.
    expect.append([name, "engagement", {"stock": bar_stock, "radius": r, "max_radial": None,
                                        "max_axial": shop_tool["em-3-8"]["flute_length_mm"], "cell": 0.1,
                                        "plunge_feed": em_plunge}])
    # The shank (its largest) passes clear of every wall the flutes (the
    # cutter's smallest) finished above it, at both ends and along the inner
    # face: a box over each end, the whole width (cnc.shank-clearance).
    import cam_nc

    shank = cam_nc.shank_clearance(plan, "em-3-8")
    for sign in (1.0, -1.0):
        ends = sorted((sign * (bar_half - SHANK_BOX_MM), sign * raw))
        expect.append([name, "shank", {
            "stock": (tuple(ends), (-bar_w, 0.0), (-bar_t, 0.0)), **shank,
            "flute_length": shop_tool["em-3-8"]["flute_length_mm"], "cell": SHANK_CELL_MM,
        }])

    # ---------------------------------------------------------- 06 / 13 underside
    def underside(key: str, half_x: float, half_y: float, inner_y: float, inner_x: float, tops: list[float], z_top: float) -> list[str]:
        up_ = Path(z_top + CLAMP_RISE_MM, z_top)
        for z in tops:
            rows = _rows(-half_y, ymax, p["face_stepover_mm"])
            wall_rows = [y for y in rows if y - r < -inner_y]
            end_rows = [y for y in rows if y - r >= -inner_y]
            _face(up_, -(half_x + r + LEAD_MM), half_x + r + LEAD_MM, wall_rows, z)
            if end_rows:
                _face(up_, -(half_x + r + LEAD_MM), -inner_x, end_rows, z)
                _face(up_, half_x + r + LEAD_MM, inner_x, end_rows, z)
        return up_.lines

    welded_y = p["welded_wall_face_mm"]
    under_top = p["under_high_max_mm"]
    tops = _levels(p["under_start_mm"], ff, p["under_level_mm"] + 1e-6)
    _agree(plan, "under_start_mm", under_top)
    lines = underside("under_rough", welded_end, p["end_bar_length_mm"] / 2, welded_y - wall_t, p["welded_x_mm"] / 2 - p["end_bar_width_mm"], tops, under_top)
    jobs.append(em_job("under_rough", "underside rough", lines, ((-welded_end, welded_end), (-welded_y, welded_y), (0.0, under_top))))
    standard("fr-harmonic-base-06-under-rough", under_top, ["em-3-8"], [[em_rpm]], ff)

    pocket_half_y = f["pocket"]["width_nominal"] / 2
    lines = underside("under_finish", flange[0], flange[1], pocket_half_y, deck[0], [0.0], ff)
    jobs.append(em_job("under_finish", "underside finish", lines, ((-flange[0], flange[0]), (-flange[1], flange[1]), (0.0, ff))))
    chamfer_d = shop_tool["chamfer"]["diameter_mm"]
    ch_rpm = float(next(op["rpm"] for s in plan["setups"] for op in s.get("operations", ()) if op.get("tool") == "chamfer"))
    ch_feed = p["chamfer_feed_mm"]
    leg_top = f["top_rim_chamfer"]["leg_nominal"]
    leg_under = f["underside_chamfer"]["leg_nominal"]
    leg_deck = f["deck_chamfer"]["leg_nominal"]
    if max(leg_top, leg_under) + CHAMFER_TIP_MM > shop_tool["chamfer"]["flute_length_mm"]:
        raise ValueError("a chamfer leg runs past the chamfer mill's flutes")

    def chamfer_job(key: str, label: str, lines_: list[str], stock: tuple) -> dict[str, Any]:
        return {"key": key, "tool": "chamfer", "label": label, "lines": lines_, "stock": stock, "shape": "chamfer",
                "dia": chamfer_d, "rpm": ch_rpm, "feed": ch_feed, "plunge": ch_feed, "flutes": 2}

    cp = Path(ff + CLAMP_RISE_MM, 0.0)
    _rrect_band(cp, *flange, CHAMFER_TIP_MM, ymax, "A", -(leg_under + CHAMFER_TIP_MM), flange[0] + CHAMFER_TIP_MM + 3.0)
    jobs.append(chamfer_job("under_chamfer", "underside rim chamfer", cp.lines, ((-flange[0], flange[0]), (-flange[1], flange[1]), (0.0, ff))))
    standard("fr-harmonic-base-13-under-finish", ff, ["em-3-8", "chamfer"], [[em_rpm], [ch_rpm]], -(leg_under + CHAMFER_TIP_MM))

    # ---------------------------------------------------------- 07 / 08 rough top
    plate_top = p["welded_plate_top_mm"]
    bar_top = p["welded_bar_top_mm"]
    plate_half_w = p["plate_width_mm"] / 2
    _agree(plan, "deck_rough_mm", deck_top + ff)
    _agree(plan, "land_rough_mm", land + ff)
    _agree(plan, "flange_rough_mm", flange_top + ff)
    past = -p["outline_past_mm"]
    # The pad's levels start from the end bars' welded top: their inner
    # edge, under the deck's .02, stands there past the plate's rim.
    pad_top = max(bar_top, land + ff)

    woc = p["outline_woc_mm"]

    def offsets(outline: tuple[float, float, float]) -> tuple[list[float], list[float]]:
        """Cutter-centre offsets round ``outline``, outermost first: the
        rings, equal bands from the welded sides in to the ring leaving
        finish_stock_mm, and the corner arcs, equal bands from the welded
        metal farthest out (the end bars' outer corners off the outline's
        corner arc) in to where the outermost ring takes at most ``woc``.
        Each band is ``woc`` wide or less."""
        hx, hy, rad = outline
        side = max(welded_end - hx, bar_half - hy)
        n = max(1, math.ceil((side - ff) / woc - 1e-9))
        ring = [ff + r + (side - ff) / n * k for k in range(n - 1, -1, -1)]
        reach = math.hypot(welded_end - (hx - rad), bar_half - (hy - rad)) - rad
        inner = ring[0] - r + woc
        m = max(0, math.ceil((reach - inner) / woc - 1e-9))
        arcs = [reach - (reach - inner) / m * (k + 1) + r for k in range(m)]
        if arcs and arcs[-1] - r < side:
            raise ValueError(f"the corner arcs round {outline} would enter the welded sides")
        return ring, arcs

    def corner_arcs(tp: Path, band: str) -> None:
        """Each corner of the band, every level of the pad then the flange,
        in its arcs: each arc entered and left in the air past the end bar
        and the wall, back to the next one's start round the corner's
        outside, and down to its level there."""
        sy = 1.0 if band == "B" else -1.0
        for sx in (-sy, sy):
            here: list[tuple[float, float]] = []
            for (hx, hy, rad), top, bottom in ((pad, pad_top, flange_top + ff), (flange, flange_top + ff, past)):
                cx, cy = hx - rad, hy - rad
                for z in _levels(top, bottom, p["rough_level_max_mm"] + 1e-6):
                    for off in offsets((hx, hy, rad))[1]:
                        x_side, y_side = (sx * (hx + off), sy * cy), (sx * cx, sy * (hy + off))
                        start, finish = (x_side, y_side) if sx == sy else (y_side, x_side)
                        out = (sx * (hx + off), sy * (hy + off))
                        if not here:
                            tp.plunge(*start, z)
                        else:
                            for x, y in (here[1], out, start):
                                tp.line(x, y)
                            tp.lines.append(f"G1 Z{_f(z)} F{{plunge}}")
                        tp.arc_ccw(start, finish, (sx * cx, sy * cy))
                        here = [finish, out]
            tp.up()

    def rough_top(band: str) -> list[str]:
        mirror = band == "B"
        tp = Path(plate_top + CLAMP_RISE_MM, plate_top)
        # The end bars first, corners and all (to their welded ends' full
        # length): every later pass that starts over them then plunges into air.
        _face_band(tp, lead, deck[0] + ff + r, -bar_half, ymax, p["face_stepover_mm"], land + ff, mirror)
        for z in _levels(plate_top, deck_top + ff, p["top_level_mm"] + 1e-6):  # the deck
            _face_band(tp, deck[0] + r + LEAD_MM, None, -plate_half_w, ymax, p["face_stepover_mm"], z, mirror)
        rim = deck[1] + ff + r
        for z in _levels(deck_top + ff, land + ff, p["top_level_mm"] + 1e-6):  # the plate's rim past the deck's sides
            # From beyond the welded ends, over the faced end bars: the
            # facing rows' scallops at their inner ends would meet a plunge there.
            row = [rim if mirror else -rim]
            _face(tp, -lead, lead, row, z)
        for z in _levels(deck_top + ff, land + ff, p["top_level_mm"] + 1e-6):
            _rrect_band(tp, *deck, ff + r, ymax, band, z, lead)
        # The pad's and the flange's sides: the band's two corners first,
        # every level, then each level's rings round the band.
        corner_arcs(tp, band)
        for outline, top, bottom in ((pad, pad_top, flange_top + ff), (flange, flange_top + ff, past)):
            for z in _levels(top, bottom, p["rough_level_max_mm"] + 1e-6):
                for off in offsets(outline)[0]:
                    _rrect_band(tp, *outline, off, ymax, band, z, lead)
        return tp.lines

    stock_top = ((-welded_end, welded_end), (-welded_y, welded_y), (-ff, plate_top))
    jobs.append(em_job("top_rough_a", "top rough, clamping A", rough_top("A"), stock_top))
    jobs.append(em_job("top_rough_b", "top rough, clamping B", rough_top("B"), stock_top))
    spot_rpm = float(next(op["rpm"] for s in plan["setups"] for op in s.get("operations", ()) if op.get("tool") == "spot"))
    spot_feed = p["spot_feed_mm"]

    def spot_job(key: str, label: str, lines_: list[str], stock: tuple) -> dict[str, Any]:
        return {"key": key, "tool": "spot", "label": label, "lines": lines_, "stock": stock, "shape": "drill",
                "dia": CENTRE_DRILL["body_mm"], "rpm": spot_rpm, "feed": spot_feed, "plunge": spot_feed, "tip_angle": CENTRE_DRILL["point_deg"]}

    mp = Path(plate_top + CLAMP_RISE_MM, plate_top)
    mark_z = plate_top - _spot_depth(p["mark_dia_mm"])
    marks = [(-p["mark_x_mm"], p["mark_y_mm"]), (p["mark_x_mm"], p["mark_y_mm"])]
    for x, y in marks:
        mp.drill(x, y, plate_top, mark_z, None)
    jobs.append(spot_job("marks", "centre-drill marks", mp.lines, stock_top))
    name = "fr-harmonic-base-07-top-rough-a"
    standard(name, plate_top, ["spot", "em-3-8"], [[spot_rpm], [em_rpm]], past)
    expect.append([f"{name}@0", "holes", {"centres": [list(m) for m in marks], "z_bottom": _r(mark_z)}])
    standard("fr-harmonic-base-08-top-rough-b", plate_top, ["em-3-8"], [[em_rpm]], past)
    # The rough top cuts the box as welded (deck up): the plate on the walls,
    # the end bars beside them, each piece at its own top, air round them.
    # Every feed move meets at most a level's depth of it (stock an earlier
    # level left standing, a corner the end bars' facing missed, is met
    # deeper), the pad's and flange's rings and corner arcs at most
    # outline_woc_mm across (not the short lead-ins along the band's
    # edge), and no cutter enters the deck, pad or flange the finish cuts
    # (each outline .02 out) below its rough height.
    bar_x0 = welded_end - p["end_bar_width_mm"]
    field_y = bar_half + 4 * r
    weld_stock = ((-(lead + r), lead + r), (-field_y, field_y), (past - 1.0, plate_top))
    weld_tops = [
        {"x": weld_stock[0], "y": weld_stock[1], "z_top": past - 1.0},
        *({"x": tuple(sorted((s * bar_x0, s * welded_end))), "y": (-bar_half, bar_half), "z_top": bar_top} for s in (1, -1)),
        *({"x": (-bar_x0, bar_x0), "y": tuple(sorted((s * plate_half_w, s * welded_y))), "z_top": plate_top - plate_t} for s in (1, -1)),
        {"x": (-p["plate_length_mm"] / 2, p["plate_length_mm"] / 2), "y": (-plate_half_w, plate_half_w), "z_top": plate_top},
    ]
    ring_levels = [_r(z) for z in (*_levels(pad_top, flange_top + ff, p["rough_level_max_mm"] + 1e-6),
                                   *_levels(flange_top + ff, past, p["rough_level_max_mm"] + 1e-6))]
    finished: list[dict[str, Any]] = []
    for what, (hx, hy, rad), z_keep in (("deck", deck, deck_top + ff), ("pad", pad, land + ff), ("flange", flange, flange_top + ff)):
        hx, hy, rad = hx + ff, hy + ff, rad + ff
        finished += [
            {"name": f"the finished {what}", "x": (-hx, hx), "y": (-(hy - rad), hy - rad), "z_top": _r(z_keep)},
            {"name": f"the finished {what}", "x": (-(hx - rad), hx - rad), "y": (-hy, hy), "z_top": _r(z_keep)},
        ]
    corners = [
        {"name": f"the finished {what}", "centre": [sx * (hx - rad), sy * (hy - rad)], "radius": rad + ff, "z_top": _r(z_keep)}
        for what, (hx, hy, rad), z_keep in (("deck", deck, deck_top + ff), ("pad", pad, land + ff), ("flange", flange, flange_top + ff))
        for sx in (1, -1) for sy in (1, -1)
    ]
    for program in ("fr-harmonic-base-07-top-rough-a@1", "fr-harmonic-base-08-top-rough-b@0"):
        expect += [
            [program, "engagement", {"stock": weld_stock, "radius": r, "max_radial": None,
                                     "max_axial": p["rough_level_max_mm"], "tops": weld_tops, "cell": 0.5,
                                     "plunge_feed": em_plunge}],
            [program, "engagement", {"stock": weld_stock, "radius": r, "max_radial": woc, "rate": 2.0,
                                     "z": ring_levels, "min_length": 20.0, "tops": weld_tops, "cell": 0.25}],
            [program, "keep_out", {"radius": r, "boxes": finished, "circles": corners}],
        ]

    # ---------------------------------------------------------- 09 / 12 finish top
    rough_top_z = deck_top + ff

    def finish_top(band: str) -> list[str]:
        mirror = band == "B"
        tp = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
        _face_band(tp, deck[0] + r + LEAD_MM, None, -deck[1], ymax, p["face_stepover_mm"], deck_top, mirror)
        rim = deck[1] + r
        _face(tp, -(pad[0] + r + LEAD_MM), pad[0] + r + LEAD_MM, [rim if mirror else -rim], land)
        _face_band(tp, pad[0] + r + LEAD_MM, deck[0] + r, -rim, ymax, p["face_stepover_mm"], land, mirror)
        lead_f = flange[0] + ff + r + LEAD_MM
        _rrect_band(tp, *deck, r, ymax, band, land, lead_f)
        _rrect_band(tp, *pad, r, ymax, band, flange_top, lead_f)
        _rrect_band(tp, *flange, r, ymax, band, past, lead_f)
        return tp.lines

    def chamfers(band: str) -> list[str]:
        cp_ = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
        for (hx, hy, rad), top, leg in ((flange, flange_top, leg_top), (pad, land, leg_top), (deck, deck_top, leg_deck)):
            _rrect_band(cp_, hx, hy, rad, CHAMFER_TIP_MM, ymax, band, top - (leg + CHAMFER_TIP_MM), hx + CHAMFER_TIP_MM + 3.0)
        return cp_.lines

    stock_fin = ((-flange[0] - ff, flange[0] + ff), (-flange[1] - ff, flange[1] + ff), (-ff, rough_top_z))
    jobs.append(em_job("top_finish_a", "top finish, clamping A", finish_top("A"), stock_fin))
    jobs.append(chamfer_job("chamfer_a", "top chamfers, clamping A", chamfers("A"), stock_fin))
    jobs.append(em_job("top_finish_b", "top finish, clamping B", finish_top("B"), stock_fin))
    jobs.append(chamfer_job("chamfer_b", "top chamfers, clamping B", chamfers("B"), stock_fin))

    # Holes: those under band A's finished deck from the deck top, the rest
    # from the rough top they are drilled through.
    covered = ymax + r

    def hole_top(y: float) -> float:
        return deck_top if y <= covered else rough_top_z

    tip = deck_top - p["deck_drill_mm"]
    sp_ = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
    spot_centres = []
    for tag, (x, y) in holes.items():
        dia = p["b1_spot_dia_mm"] if tag == "B1" else p["mark_dia_mm"]
        bottom = hole_top(y) - _spot_depth(dia)
        sp_.drill(x, y, hole_top(y), bottom, None)
        spot_centres.append([_r(x), _r(y), _r(bottom)])
    jobs.append(spot_job("hole_spots", "spot B1, C1-C5", sp_.lines, stock_fin))
    d43, d7 = shop_tool["drill-43"]["diameter_mm"], shop_tool["drill-7"]["diameter_mm"]
    if not f["seat_b1"]["dia"][0] - PLAN_TOL_MM <= d43 <= f["seat_b1"]["dia"][1]:
        raise ValueError("#43 outside B1's tap-drill band")
    if not f["seat_c1"]["dia"][0] - PLAN_TOL_MM <= d7 <= f["seat_c1"]["dia"][1]:
        raise ValueError("#7 outside C1's tap-drill band")
    if tip + _point(d7) > pocket_depth:  # the pocket ceiling, Z0 the underside
        raise ValueError("the C drills' full diameter does not reach the pocket ceiling")
    rpm_of = {op.get("tool"): float(op["rpm"]) for s in plan["setups"] for op in s.get("operations", ()) if "rpm" in op}

    def drill_job(key: str, tool: str, label: str, lines_: list[str], feed: float) -> dict[str, Any]:
        return {"key": key, "tool": tool, "label": label, "lines": lines_, "stock": stock_fin, "shape": "drill",
                "dia": shop_tool[tool]["diameter_mm"], "rpm": rpm_of[tool], "feed": feed, "plunge": feed, "tip_angle": DRILL_POINT_DEG}

    b1 = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
    b1.drill(*holes["B1"], hole_top(holes["B1"][1]), tip, p["b1_peck_mm"])
    jobs.append(drill_job("b1_drill", "drill-43", "drill B1", b1.lines, p["b1_feed_mm"]))
    cdr = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
    for tag in ("C1", "C3", "C5", "C4", "C2"):
        cdr.drill(*holes[tag], hole_top(holes[tag][1]), tip, p["c_peck_mm"])
    jobs.append(drill_job("c_drill", "drill-7", "drill C1-C5", cdr.lines, p["c_feed_mm"]))
    name = "fr-harmonic-base-09-top-finish-a"
    standard(name, rough_top_z, ["em-3-8", "chamfer", "spot", "drill-43", "drill-7"],
             [[em_rpm], [ch_rpm], [spot_rpm], [rpm_of["drill-43"]], [rpm_of["drill-7"]]], past)
    expect += [
        [f"{name}@2", "holes", {"centres": spot_centres, "z_bottom": 0.0}],
        [f"{name}@3", "holes", {"centres": [list(holes["B1"])], "z_bottom": _r(tip)}],
        [f"{name}@4", "holes", {"centres": [list(holes[t]) for t in ("C1", "C2", "C3", "C4", "C5")], "z_bottom": _r(tip)}],
    ]
    standard("fr-harmonic-base-12-top-finish-b", rough_top_z, ["em-3-8", "chamfer"], [[em_rpm], [ch_rpm]], past)

    # Hand-tap stops: the guide over the hole, the controller Idle.
    def tap_stop(key: str, name_: str, tag: str, what: str) -> None:
        x, y = holes[tag]
        manual[key] = {
            "tool": numbers["tap-guide"],
            "label": names["tap-guide"],
            "setting": f"SPINDLE STAYS OFF. NEXT: {what} TAP IN {tag}",
            "gcode": [
                f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
                f"G0 X{_f(x)} Y{_f(y)}",
                f"({what} TAP IN {tag}. JOG Z DOWN TO PUSH THE GUIDE POINT HOME IN THE WRENCH, TAP BY HAND THROUGH, JOG Z UP CLEAR)",
                "M30",
            ],
        }
        expect.append([name_, "tap_stop", {"tool": numbers["tap-guide"], "at": [_r(x), _r(y)], "machine_top": MACHINE_Z_TOP_MM}])
        expect.append([name_, "air_feed", {"z_top": rough_top_z}])

    tap_stop("tap_b1", "fr-harmonic-base-10-b1-tap", "B1", "4-40")
    tap_stop("tap_c1", "fr-harmonic-base-11-c-tap", "C1", "1/4-20")
    tap_stop("tap_c2", "fr-harmonic-base-19-c2-tap", "C2", "1/4-20")

    # ---------------------------------------------------------- 14 cross seats
    seat = f["cross_seat_west_front"]
    cross_x = abs(seat["at"][0])
    _agree(plan, "cross_x_mm", cross_x)
    cross_y = -seat["at"][1]
    pad_face = abs(pad[1])
    sf_depth = p["spotface_depth_mm"]
    if not seat["spotface_depth"][0] <= sf_depth <= seat["spotface_depth"][1]:
        raise ValueError("spotface depth outside its band")
    d_sf = shop_tool["spotface-em"]["diameter_mm"]
    sf_path = (seat["spotface_dia_nominal"] - d_sf) / 2
    centres = [(-cross_x, cross_y), (cross_x, cross_y)]
    xp = Path(CLAMP_RISE_MM / 3, 0.0)
    for cx, cy in centres:
        xp.rapid(cx, cy)
        xp.lines.append(f"G0 Z{_f(SAFE_MM)}")
        for z in _levels(0.0, -sf_depth, p["spotface_level_mm"] + 1e-6):
            xp.lines.append(f"G1 Z{_f(z)} F{{plunge}}")
            xp.line(cx + sf_path, cy)
            xp.arc_ccw((cx + sf_path, cy), (cx + sf_path, cy), (cx, cy), cw=True)
            xp.line(cx, cy)
        xp.lines.append(f"G0 Z{_f(SAFE_MM)}")
        xp.z = SAFE_MM
    xp.up()
    sf_rpm = rpm_of["spotface-em"]
    jobs.append({"key": "spot_faces", "tool": "spotface-em", "label": "cross-screw spot faces", "lines": xp.lines,
                 "stock": ((-flange[0], flange[0]), (-deck_top, 0.0), (-(2 * pad_face), 0.0)), "shape": "endmill",
                 "dia": d_sf, "rpm": sf_rpm, "feed": p["spotface_feed_mm"], "plunge": p["spotface_feed_mm"], "flutes": 2})
    stub = Path(CLAMP_RISE_MM / 3, 0.0)
    for cx, cy in centres:
        stub.drill(cx, cy, 0.0, -p["stub_depth_mm"], None)
    xstock = ((-flange[0], flange[0]), (-deck_top, 0.0), (-(2 * pad_face), 0.0))
    jobs.append({**drill_job("stub", "stub-4", "#4 clearance", stub.lines, p["stub_feed_mm"]), "stock": xstock})
    # The #4 and the #21 are held on their shanks: each one's whole flute
    # stands out of the collet.
    for tool, out in (("stub-4", "stub_out_mm"), ("drill-21", "drill_21_out_mm")):
        if p[out] < shop_tool[tool]["flute_length_mm"]:
            raise ValueError(f"{tool} stands out less than its flutes: the collet would grip them")
    if p["drill_21_peck_mm"] > shop_tool["drill-21"]["diameter_mm"] + 1e-6:
        raise ValueError("the #21 pecks more than one diameter")
    if shop_tool["drill-21"]["flute_length_mm"] < p["cross_tip_mm"] - sf_depth:
        raise ValueError("the #21's flutes end below the spot face's floor at the hole's bottom: its chips cannot leave")
    # The #21 enters at half its feed for its first drill_21_start_mm (owner
    # question timed out 2026-12-07; default applied (Q64 D confirmed for
    # MHA-FR-01, stiffer #21 settings); owner may reverse; no precedent;
    # #2144), inside the first peck.
    start_mm, start_feed = p["drill_21_start_mm"], p["drill_21_start_feed_mm"]
    _agree(plan, "drill_21_start_feed_mm", p["drill_21_feed_mm"] / 2)
    cross_tip = -p["cross_tip_mm"]
    t21_top = -p["stub_depth_mm"]
    t21_steps = _steps(t21_top, cross_tip, p["drill_21_peck_mm"] + 1e-6)
    if not 0.0 < start_mm < t21_top - t21_steps[0]:
        raise ValueError("the #21's half-feed start does not end inside its first peck")
    t21 = Path(CLAMP_RISE_MM / 3, 0.0)
    for cx, cy in centres:
        t21.rapid(cx, cy)
        t21.lines.append(f"G0 Z{_f(SAFE_MM)}")
        last = t21_top
        for depth in t21_steps:
            t21.lines.append(f"G0 Z{_f(last + 0.5)}")
            if last == t21_top:
                t21.lines.append(f"G1 Z{_f(last - start_mm)} F{{plunge}}")
            t21.lines.append(f"G1 Z{_f(depth)} F{{feed}}")
            t21.lines.append(f"G0 Z{_f(SAFE_MM)}")
            last = depth
        t21.z = SAFE_MM
    t21.up()
    jobs.append({**drill_job("tap_drill", "drill-21", "#21 tap drills", t21.lines, p["drill_21_feed_mm"]), "plunge": start_feed, "stock": xstock})
    name = "fr-harmonic-base-14-cross"
    standard(name, 0.0, ["spotface-em", "stub-4", "drill-21"], [[sf_rpm], [rpm_of["stub-4"]], [rpm_of["drill-21"]]], cross_tip)
    expect += [
        [f"{name}@0", "holes", {"centres": [list(c) for c in centres], "z_bottom": _r(-sf_depth)}],
        [f"{name}@1", "holes", {"centres": [list(c) for c in centres], "z_bottom": _r(-p["stub_depth_mm"])}],
        [f"{name}@2", "holes", {"centres": [list(c) for c in centres], "z_bottom": _r(cross_tip)}],
        # The #21 extension drill 2.50 out at L/D 13.6 (delegated ruling
        # (Main) 2026-12-07, Q77; precedent owner ruling Q31 A; #2144): pecks of one diameter or less from the
        # #4 hole's floor, at the reduced deep-hole feed, its first
        # drill_21_start_mm at half that (the default applied above).
        [f"{name}@2", "pecks", {"z_top": _r(-p["stub_depth_mm"]), "peck": p["drill_21_peck_mm"], "feed": p["drill_21_feed_mm"],
                                "start": [start_mm, start_feed]}],
    ]

    # ---------------------------------------------------------- 15-18 sockets
    sock = sockets["A1"]
    floor = land - sock["depth_nominal"]
    socket_top = land
    inner_path = (p["socket_rough_dia_mm"] - d_em) / 2 / 2
    outer_path = (p["socket_rough_dia_mm"] - d_em) / 2
    if inner_path >= r:
        raise ValueError("the first helix leaves a core")
    _agree(plan, "socket_helix_dia_mm", 2 * inner_path + d_em)
    sizes_last = p["socket_first_dia_mm"] + (SOCKET_CIRCLES - 1) * p["socket_step_mm"]
    _agree(plan, "socket_last_dia_mm", sizes_last)
    sizes = [p["socket_first_dia_mm"] + k * p["socket_step_mm"] for k in range(SOCKET_CIRCLES)]
    stops = SOCKET_CIRCLES - 1
    for i, tag in enumerate(("A2", "A4", "A1", "A3")):
        bp_ = Path(socket_top + CLAMP_RISE_MM, socket_top)
        bp_.lines.append(SOCKET_WCS[tag])
        for path_r in (inner_path, outer_path):
            start_z = socket_top + SAFE_MM
            bp_.rapid(path_r, 0.0)
            bp_.lines.append(f"G0 Z{_f(start_z)}")
            turns = math.ceil((start_z - floor) / p["socket_helix_mm"] - 1e-9)
            for k in range(turns):
                bp_.arc_ccw((path_r, 0.0), (path_r, 0.0), (0.0, 0.0), z=start_z - (start_z - floor) * (k + 1) / turns, cw=True, feed="plunge")
            bp_.arc_ccw((path_r, 0.0), (path_r, 0.0), (0.0, 0.0), cw=True)
            bp_.line(0.0, 0.0)
            bp_.up()

        def circle(pth: Path, dia: float) -> None:
            pr = (dia - d_em) / 2
            pth.rapid(0.0, 0.0)
            pth.lines.append(f"G0 Z{_f(floor + SAFE_MM)}")
            pth.lines.append(f"G1 Z{_f(floor)} F{{feed}}")
            pth.line(pr, 0.0)
            pth.arc_ccw((pr, 0.0), (pr, 0.0), (0.0, 0.0), cw=True)
            pth.line(0.0, 0.0)
            pth.z = floor
            pth.up()

        circle(bp_, sizes[0])
        stock_s = ((-30.0, 30.0), (-30.0, 30.0), (floor - 5.0, socket_top))
        jobs.append(em_job(f"{tag}_bore", f"socket {tag}", bp_.lines, stock_s))
        for n in range(1, SOCKET_CIRCLES):
            manual[f"{tag}_stop{n}"] = {
                "tool": numbers["em-3-8"],
                "label": names["em-3-8"],
                "setting": "SPINDLE STAYS OFF",
                "gcode": [
                    f"G0 Z{_f(socket_top + CLAMP_RISE_MM)}",
                    "M5",
                    f"%msg PAUSE: SPINDLE STOPPED. TRY THE MHA-FR-03 TUBE IN {tag}. SLIDES IN BY HAND, NO ROCK: RESET, NEXT FILE."
                    " TIGHT: CYCLE START (THE NEXT CIRCLE)",
                    "M0",
                ],
            }
            cp2 = Path(socket_top + CLAMP_RISE_MM, socket_top)
            circle(cp2, sizes[n])
            jobs.append(em_job(f"{tag}_circle{n + 1}", f"socket {tag} circle {n + 1}", cp2.lines, stock_s))
        name = f"fr-harmonic-base-{15 + i:02d}-socket-{tag.lower()}"
        standard(name, socket_top, ["em-3-8"], [[em_rpm]], floor, pauses=stops, spindle_off=True)

    # Each clamping's paths stay on its own band (A: Y up to the overlap past
    # the middle; B mirrored), where the other band's step clamps stand, and
    # every program fits the mill's Y travel.
    by_key = {j["key"]: j for j in jobs}
    for key in ("top_rough_a", "top_finish_a", "chamfer_a", "top_rough_b", "top_finish_b", "chamfer_b",
                "under_rough", "under_finish", "under_chamfer"):
        lo, hi = _y_extent(by_key[key]["lines"])
        past = -lo if key.endswith("_b") else hi
        if past > ymax + 1e-6:
            raise ValueError(f"{key} runs to {past:.3f} past the middle, over its band's {ymax:.3f}")
    travel_y = shop["machines"]["pm-30mv"]["travel_mm"]["y"]
    for program, sections in PROGRAMS:
        keys = [k for sec in sections for k in ((sec,) if isinstance(sec, str) else sec)]
        spans = [_y_extent(by_key[k]["lines"]) for k in keys if k in by_key]
        if spans and max(h for _, h in spans) - min(lo for lo, _ in spans) > travel_y:
            raise ValueError(f"{program} spans more than the mill's {travel_y} mm Y travel")

    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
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
    section, its model the section's stock box; returns {"ops": {key: op}}."""
    doc = rt.document()
    ops: dict[str, Any] = {}
    for section in ctx["jobs"]:
        model = rt.box(doc, f"{section['key']} stock", *section["stock"])
        target = rt.job(doc, section["label"], [model], section["stock"])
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
        ops[section["key"]] = rt.custom(target, tc, section["label"], section["lines"])
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}


# The base is welded from seven pieces milled flat before welding, then
# machined as a box: the as-machined report models one box or bar blank in
# one setup frame and has no weldment to start from.
AS_MACHINED_NOT_COVERED = (
    "a weldment of seven pieces milled before welding and machined after it;"
    " the as-machined report has no welded blank to start from"
)

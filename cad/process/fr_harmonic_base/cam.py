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
welding (files 01-06, each lying flat on 1-2-3 blocks): the plate's edges and
ends, the walls and ribs to height and length (the ribs' half-lap notches),
the end bars to length and width with their pocket share round the bosses and
lugs. The welded box is then roughed (07-08 deck down, 09 marks and 10-11 deck
up, in two clampings A and B), rested overnight and finished (12-17 deck up,
18-19 deck down), the cross-screw seats drilled on the angle plate (20) and
the four sockets bored in their transferred work offsets (21-24). Taps go by
hand under the tap guide (15, 17).

A clamp move is a file boundary, never an M0 (owner decision 2026-11-11,
Pedro): the plate (01, 02) and each band (07-08, 10-11, 12-13, 18-19) is cut
in two files, the span the clamps first hold off, then, once the operator has
moved them onto that cut span, the span they held. FluidNC refuses jogs in the
Hold an M0 leaves, and the shop's rerun rule (Feed Hold or chatter: run the
file again from its start, cuts made cut air) does not hold across the move:
the first span's passes run where the moved clamps then stand. Each file ends
lifted, the controller Idle, and the next loads its tool (``M6``), so it
moves across with the head parked high before it lowers.

The PM-30MV reaches Y 10.92-190.92 mm back from the table's front edge (owner
measurement 2026-12-09, #4238: 0.43 in at Y min, usable Y travel 180 mm;
cnc.toml cnc.pm-30mv) and the
column's bellows bracket stands just above the table behind it (owner
2026-12-08): every table setup cuts the band of the part toward the column,
its other half over the table's front edge, and the part is turned end for
end about the vertical for the other band. Each clamping is declared in
``clampings`` (cam_nc holds it to the travel and to the spindle's reach on
the table).

Work frames (each program's G54 unless named; +Y away from the operator):
- 01, 02: X0 midway between the plate's ends, Y0 the edge being ripped (the far one, the plate at -Y), Z0 its top.
- 03-05: X0 midway between the sawn ends, Y0 the far edge (the piece at -Y), Z0 its top.
- 06: X0 midway between the sawn ends, Y0 the outer face (the bar at -Y), Z0 the bar's top as it lies.
- 07, 08, 18, 19: deck down; X0 midway between the ends, Y0 the frame's middle, Z0 the finished underside.
- 09-17: deck up; X0 midway between the ends, Y0 the frame's middle, Z0 the finished underside.
  Clamping A (the front band, model -Z, toward the column): X the model X, Y minus the model Z.
  Clamping B (the rear band toward the column): X minus the model X, Y the model Z.
- 20: on the angle plate; X0 midway between the flange's ends, Y0 the underside (the part at -Y), Z0 the pad's face, up.
- 21-24: deck up; each socket's own G55-G58 (X0 Y0 its transferred centre, Z0 the finished underside).

Toolpath rules (owner rulings 2026-11-16; #3691): faces zigzag; every side
pass and outline cuts conventional (M3: the stock on the cutter's left);
plunges beside the stock at the cutting feed, real G0 above it (06's share
columns come down past the levels already cut at descent_feed_mm, then at the
cutting feed, #4727); drills peck
with full retracts. The sockets' fit to MHA-FR-03's tube is found by trying it
after each finishing circle (M5, M0): a look-only stop, the tube tried and
taken out again, so the file still reruns from its start (the bores before
the stop cut air). The file is reset at the stop where the tube slides in, so
each socket is a file of its own.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "fr_harmonic_base"
COMMENT = "MHA-FR-01 harmonic base"
# Programs in order, each listing its operation keys (a literal: graph loading
# reads the names by AST). A program whose keys are grouped in tuples is one
# section per group (a FreeCAD Job, or a manual section: the socket's tube
# stops), joined at M6 tool changes and M0 stops. A clamp move splits a cut
# into two files (``-far``/``-near``; the plate's ``-ends``), never an M0.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("fr-harmonic-base-01-plate", ("plate",)),
    ("fr-harmonic-base-02-plate-ends", ("plate_near",)),
    ("fr-harmonic-base-03-wall", ("wall",)),
    ("fr-harmonic-base-04-long-rib", ("long_rib",)),
    ("fr-harmonic-base-05-cross-rib", ("cross_rib",)),
    ("fr-harmonic-base-06-end-bar", ("end_bar",)),
    ("fr-harmonic-base-07-under-rough-far", ("under_rough",)),
    ("fr-harmonic-base-08-under-rough-near", ("under_rough_near",)),
    ("fr-harmonic-base-09-marks", ("marks",)),
    ("fr-harmonic-base-10-top-rough-far", ("top_rough",)),
    ("fr-harmonic-base-11-top-rough-near", ("top_rough_near",)),
    ("fr-harmonic-base-12-top-finish-far", (("top_finish",), ("top_chamfer",))),
    ("fr-harmonic-base-13-top-finish-near", (("top_finish_near",), ("top_chamfer_near",))),
    ("fr-harmonic-base-14-holes-a", (("spots_a",), ("drill_a",))),
    ("fr-harmonic-base-15-c-tap", (("tap_c1",),)),
    ("fr-harmonic-base-16-holes-b", (("spots_b",), ("b1_drill",), ("drill_b",))),
    ("fr-harmonic-base-17-b1-tap", (("tap_b1",),)),
    ("fr-harmonic-base-18-under-finish-far", (("under_finish",), ("under_chamfer",))),
    ("fr-harmonic-base-19-under-finish-near", (("under_finish_near",), ("under_chamfer_near",))),
    ("fr-harmonic-base-20-cross", (("spot_faces",), ("stub",), ("tap_drill",))),
    ("fr-harmonic-base-21-socket-a2", (("A2_bore",), ("A2_stop1",), ("A2_circle2",), ("A2_stop2",), ("A2_circle3",), ("A2_stop3",), ("A2_circle4",), ("A2_stop4",), ("A2_circle5",), ("A2_stop5",), ("A2_circle6",))),
    ("fr-harmonic-base-22-socket-a4", (("A4_bore",), ("A4_stop1",), ("A4_circle2",), ("A4_stop2",), ("A4_circle3",), ("A4_stop3",), ("A4_circle4",), ("A4_stop4",), ("A4_circle5",), ("A4_stop5",), ("A4_circle6",))),
    ("fr-harmonic-base-23-socket-a1", (("A1_bore",), ("A1_stop1",), ("A1_circle2",), ("A1_stop2",), ("A1_circle3",), ("A1_stop3",), ("A1_circle4",), ("A1_stop4",), ("A1_circle5",), ("A1_stop5",), ("A1_circle6",))),
    ("fr-harmonic-base-24-socket-a3", (("A3_bore",), ("A3_stop1",), ("A3_circle2",), ("A3_stop2",), ("A3_circle3",), ("A3_stop3",), ("A3_circle4",), ("A3_stop4",), ("A3_circle5",), ("A3_stop5",), ("A3_circle6",))),
)
# Every program loads its own first tool: each runs in a setup of its own (or
# after a clamp move), and the taps' guide must set its length.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task on a vise setup whose parallels break it.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the saw, the hand tools, the collets and taps are not).
CAM_TOOLS = ("em-3-8", "spot", "drill-43", "drill-7", "chamfer", "spotface-em", "stub-4", "drill-21", "tap-guide")
IN = 25.4
# A probe touch starts the ball's centre this far off the face (the standing
# page's Zeroing row, .20-.25 in): the reach and jog checks take the far end.
PROBE_START_MM = 0.25 * IN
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
# The end bar's share: how much each rough level leaves on both walls of an
# inside corner for the finish pass, whose whole front meets it there: along
# the travel, at most twice this (no corner is under 60°), under one tooth's
# advance (context refuses more); over the mill's repeatability and runout.
CORNER_LEAVE_MM = 0.03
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
# The deck holes each clamping drills (its band's): A the front band's C1,
# C3, C5 and the two reference holes, B the rear band's B1, C2, C4. B is
# re-picked on the reference holes, which lie within an inch of the middle
# so both placements reach them (owner ruling 2026-12-08, #4225).
HOLE_KEYS_A = ("seat_c1", "seat_c3", "seat_c5", "ref_hole_r1", "ref_hole_r2")
HOLE_KEYS_B = ("seat_b1", "seat_c2", "seat_c4")
REF_TAGS = ("R1", "R2")
SOCKET_TAGS = ("A1", "A2", "A3", "A4")
# Each socket's work offset (the plan's G55-G58 from MHA-FR-02's record).
SOCKET_WCS = {"A1": "G55", "A2": "G56", "A3": "G57", "A4": "G58"}
# Finishing circles each socket gets: from the first size up in steps; the
# tube is tried after each but the last.
SOCKET_CIRCLES = 6
# At each trial M0 stop (#4254), the 3/8 end mill lifts CLAMP_RISE_MM and
# parks 14.00 in inboard along X (toward the opposite end of the 18 in base,
# Y unchanged): stays within the clamping's existing G54 X = ±8.07 in reach
# while putting 13.50 in of horizontal air between the spindle axis and the
# Ø1.00 x 41.0 in MHA-FR-03 tube so the vertical tube clears the PM-30MV head
# housing, left-side control box, and right-side quill downfeed handles.
SOCKET_PARK_X_MM = 14.0 * IN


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


def _ys(lines: list[str]) -> list[float]:
    """Every Y the lines take the tool to in part coordinates: each move's
    end and, for a ``G2``/``G3`` (I J from its start), the arc's lowest and
    highest Y when it sweeps through them (a full circle, start = end,
    through both). Machine moves (``G53``) and ``%`` lines are not."""
    ys: list[float] = []
    x = y = None
    for line in lines:
        if line.startswith(("G53", "%")):
            continue
        words = {k: float(v) for k, v in re.findall(r"\b([XYIJ])(-?[\d.]+)", line)}
        nx, ny = words.get("X", x), words.get("Y", y)
        if line.startswith(("G2 ", "G3 ")) and x is not None and y is not None and nx is not None and ny is not None:
            cx, cy = x + words.get("I", 0.0), y + words.get("J", 0.0)
            r = math.hypot(x - cx, y - cy)
            a0, a1 = math.atan2(y - cy, x - cx), math.atan2(ny - cy, nx - cx)
            sign = -1.0 if line.startswith("G2 ") else 1.0
            sweep = (sign * (a1 - a0)) % math.tau or math.tau
            for aim, value in ((math.pi / 2, cy + r), (-math.pi / 2, cy - r)):
                if (sign * (aim - a0)) % math.tau <= sweep + 1e-9:
                    ys.append(value)
        if "Y" in words:
            ys.append(words["Y"])
        x, y = nx, ny
    return ys


def _y_extent(lines: list[str]) -> tuple[float, float]:
    """The lowest and highest Y a job's lines take the tool to (:func:`_ys`)."""
    ys = _ys(lines)
    return min(ys), max(ys)


def _turned(lines: list[str]) -> list[str]:
    """``lines`` with the part turned end for end about the vertical (X and Y,
    and the arcs' I and J, negated): a rotation, so each cut keeps its hand
    (conventional stays conventional)."""
    def flip(m: re.Match[str]) -> str:
        return m[0] if float(m[3]) == 0.0 else f"{m[1]}{'' if m[2] else '-'}{m[3]}"
    return [re.sub(r"\b([XYIJ])(-?)([\d.]+)", flip, line) for line in lines]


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

    def descend(self, x: float, y: float, cut_to: float, z: float) -> None:
        """Down to ``z`` in the air beside a column already cut to ``cut_to``:
        at ``{descent}`` to SAFE_MM above that floor, then at ``{feed}``."""
        self.rapid(x, y)
        self.lines.append(f"G0 Z{_f(self.top + SAFE_MM)}")
        self.lines.append(f"G1 Z{_f(cut_to + SAFE_MM)} F{{descent}}")
        self.lines.append(f"G1 Z{_f(z)} F{{feed}}")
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


def _rrect_band(p: Path, hx: float, hy: float, rad: float, off: float, ymax: float, band: str, z: float, lead_x: float,
                y_from: float | None = None) -> None:
    """One level of a rounded rectangle's outline (half sizes ``hx``, ``hy``,
    corners ``rad``), the cutter centre ``off`` outside it, over band A (Y up
    to ``ymax``) or B (Y from ``-ymax``, or from ``y_from``: the ends' legs
    below it are :func:`_end_legs`'), counter-clockwise round the part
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
        y0 = -ymax if y_from is None else y_from
        p.plunge(lead_x, y0, z)
        p.line(hx + o, y0)
        p.line(hx + o, cy)
        p.arc_ccw((hx + o, cy), (cx, hy + o), (cx, cy))
        p.line(-cx, hy + o)
        p.arc_ccw((-cx, hy + o), (-(hx + o), cy), (-cx, cy))
        p.line(-(hx + o), y0)
        p.line(-lead_x, y0)
    p.up()


def _end_legs(p: Path, hx: float, off: float, ymax: float, y_to: float, z: float, lead_x: float) -> None:
    """Band B's outline ends from ``-ymax`` to ``y_to`` (the rest of
    :func:`_rrect_band` from ``y_to``), each the same way round the part:
    the +X end in from ``lead_x`` up to ``y_to`` and out along it, the -X end
    in along ``y_to`` and down, out at ``-ymax``."""
    x = hx + off
    p.plunge(lead_x, -ymax, z)
    p.line(x, -ymax)
    p.line(x, y_to)
    p.line(lead_x, y_to)
    p.up()
    p.plunge(-lead_x, y_to, z)
    p.line(-x, y_to)
    p.line(-x, -ymax)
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


def _face_band(p: Path, x_out: float, x_in: float | None, y_lo: float, y_hi: float, step: float, z: float, mirror: bool,
               window: tuple[float, float] = (-math.inf, math.inf)) -> None:
    """Rows from ``y_hi`` to ``y_lo`` (or ``-y_hi`` to ``-y_lo`` when ``mirror``),
    those inside ``window`` (lowest, highest): full length ±``x_out``, or,
    with ``x_in``, each end from ±``x_out`` to ±``x_in``."""
    rows = _rows(y_lo, y_hi, step)
    if mirror:
        rows = [-y for y in rows]
    rows = [y for y in rows if window[0] <= y < window[1]]
    if not rows:
        return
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
    # Deck up (09-17, 21-24) the frame lies with the band being cut toward
    # the column. Clamping A, the front band (model -Z) toward it: machine X
    # is the model X, machine Y minus the model Z. Clamping B, turned end for
    # end: machine X minus the model X, machine Y the model Z (the W end on
    # the operator's right).
    model = {f[k]["tag"]: (f[k]["at"][0], f[k]["at"][2]) for k in (*HOLE_KEYS_A, *HOLE_KEYS_B)}
    holes_a = {f[k]["tag"]: (model[f[k]["tag"]][0], -model[f[k]["tag"]][1]) for k in HOLE_KEYS_A}
    holes_b = {f[k]["tag"]: (-model[f[k]["tag"]][0], model[f[k]["tag"]][1]) for k in HOLE_KEYS_B}
    refs_b = {tag: (-x, z) for tag, (x, z) in model.items() if tag in REF_TAGS}
    sockets = {f[k]["tag"]: f[k] for k in ("socket_a1", "socket_a2", "socket_a3", "socket_a4")}
    # The plan prints each hole in its clamping's frame: A's C1 at X minus
    # c1_x, C3 and C5 at plus; B's C2 and C4 at X minus; Y each as signed
    # below; R1 and R2 at X ±r_x, Y r_y in A (minus in B).
    for key, value in (("c1_x_mm", -holes_a["C1"][0]), ("c1_y_mm", holes_a["C1"][1]), ("c3_x_mm", holes_a["C3"][0]),
                       ("c3_y_mm", holes_a["C3"][1]), ("c5_x_mm", holes_a["C5"][0]), ("c5_y_mm", holes_a["C5"][1]),
                       ("c2_x_mm", -holes_b["C2"][0]), ("c2_y_mm", holes_b["C2"][1]), ("c4_x_mm", -holes_b["C4"][0]),
                       ("b1_x_mm", holes_b["B1"][0]), ("b1_y_mm", holes_b["B1"][1]),
                       ("r_x_mm", holes_a["R2"][0]), ("r_y_mm", holes_a["R2"][1])):
        _agree(plan, key, value)
    if holes_a["R1"] != (-holes_a["R2"][0], holes_a["R2"][1]):
        raise ValueError("R1 and R2 are not one pair about the middle")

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
    # The ends in two spans along Y, split at plate_end_split_mm: first (file
    # 01) the span away from the edge (over the table's front edge), while the
    # two clamps from the middle T-slot hold the plate by the edge, toes over
    # the blocks there; file 01 ends lifted and the operator moves them to the
    # front T-slot, toes over the front blocks on the span already cut; then
    # file 02 cuts the span by the edge. No clamp ever crosses an end where
    # the cutter runs, and file 01 never runs again once they have moved.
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
    # Written with the edge at Y0 and the plate at +Y, posted turned end for
    # end: the edge toward the column, the plate at -Y, over the front edge.
    plate_stock = ((-raw_half, raw_half), (-12 * IN, 0.0), (-plate_t, 0.0))
    jobs.append(em_job("plate", "plate edge and ends' spans off the edge", _turned(pp.lines), plate_stock))
    pn = Path(CLAMP_RISE_MM, 0.0)
    ends(pn, rip - r - LEAD_MM, split, "feed")
    jobs.append(em_job("plate_near", "plate ends' spans by the edge", _turned(pn.lines), plate_stock))
    standard("fr-harmonic-base-01-plate", 0.0, ["em-3-8"], [[em_rpm]], deep)
    standard("fr-harmonic-base-02-plate-ends", 0.0, ["em-3-8"], [[em_rpm]], deep)

    # ---------------------------------------------------------- 03-05 strips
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
    strip("wall", "fr-harmonic-base-03-wall", p["plate_length_mm"], p["wall_saw_mm"], wall_w, p["wall_height_mm"], wall_t,
          p["strip_level_mm"], p["strip_stepover_mm"], 1, None)
    strip("long_rib", "fr-harmonic-base-04-long-rib", p["long_rib_length_mm"], p["long_rib_saw_mm"], rib_w, p["rib_height_mm"], rib_t,
          p["rib_level_mm"], p["strip_stepover_mm"], 3, (p["long_rib_notch_x_mm"], p["notch_width_mm"], p["notch_depth_mm"]))
    strip("cross_rib", "fr-harmonic-base-05-cross-rib", p["cross_rib_length_mm"], p["cross_rib_saw_mm"], rib_w, p["rib_height_mm"], rib_t,
          p["rib_level_mm"], p["strip_stepover_mm"], 3, (p["cross_rib_notch_x_mm"], p["notch_width_mm"], p["notch_depth_mm"]))

    # ---------------------------------------------------------- 06 end bar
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
    # Op 570 reads the lugs' stations off file 06's programmed offsets: the
    # lug's inner face off the share's back wall, its end face from its boss's
    # centre.
    _agree(plan, "lug_rise_mm", abs(lug_y_lo - back))
    _agree(plan, "lug_set_in_mm", abs(bosses[0][0]) - abs(lug_x_in))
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
    columns = _rows(-(share_half - e), share_half - e, p["rough_stepover_mm"])[1:-1]  # from +X stepping -X

    # The columns stop where they meet a boss, a lug or the back wall, and
    # leave a piece standing beside each boss and a ridge between every two
    # (#4749). So each level then runs along the walls, bosses and lugs at the
    # finish pass's allowance, up the two end columns' own lines. In each
    # inside corner it reaches on to CORNER_LEAVE_MM off both walls and back:
    # the cutter roughs and finishes at one radius, so a corner left at the
    # allowance would stand across the finish cutter's whole front.
    bxl, by = -abs(bosses[0][0]), bosses[0][1]

    def share_nodes(deep_level: bool, off: float) -> list[tuple[tuple[float, float], tuple[float, float] | None, bool]]:
        """The cutter's centres ``off`` from the share's walls, conventional,
        from the open face and back out to it: each move's end, its arc's
        centre (``None``: a line) and whether it ends in an inside corner."""
        R = boss_r + off
        wall_x = share_half - off
        back_y = back - off
        y1 = by - math.sqrt(R * R - (wall_x - abs(bxl)) ** 2)
        west, east = (bxl, by), (-bxl, by)
        nodes: list[tuple[tuple[float, float], tuple[float, float] | None, bool]] = [
            ((-wall_x, share_out), None, False), ((-wall_x, y1), None, True)]
        if deep_level:
            ly = lug_y_lo - off
            dx = math.sqrt(R * R - (ly - by) ** 2)
            nodes += [
                ((bxl + dx, ly), west, True),
                ((-lug_x_in, ly), None, False),
                ((-lug_x_in + off, lug_y_lo), (-lug_x_in, lug_y_lo), False),
                ((-lug_x_in + off, back_y), None, True),
                ((lug_x_in - off, back_y), None, True),
                ((lug_x_in - off, lug_y_lo), None, False),
                ((lug_x_in, ly), (lug_x_in, lug_y_lo), False),
                ((-bxl - dx, ly), None, True),
            ]
        else:
            dx = math.sqrt(R * R - (back_y - by) ** 2)
            nodes += [((bxl + dx, back_y), west, True), ((-bxl - dx, back_y), None, True)]
        return [*nodes, ((wall_x, y1), east, True), ((wall_x, share_out), None, False)]

    if 2 * CORNER_LEAVE_MM > setting["chip_load_mm_per_tooth"]:
        raise ValueError(f"a share corner left {CORNER_LEAVE_MM} for the finish takes more than one tooth's advance")

    def contour(deep_level: bool, off: float, reach: float | None = None) -> None:
        """Cut along :func:`share_nodes`, the cutter already down at the first;
        with ``reach``, on into each inside corner to that offset and back."""
        nodes = share_nodes(deep_level, off)
        corners = share_nodes(deep_level, off if reach is None else reach)
        for (start, _c, _i), (end, centre, inside), (corner, _d, _j) in zip(nodes, nodes[1:], corners[1:]):
            if centre is None:
                bp.line(*end)
            else:
                bp.arc_ccw(start, end, centre)
            if inside and reach is not None:
                bp.line(*corner)
                bp.line(*end)
    # Each column comes down in the air in front of the inner face, LEAD_MM
    # off it as file 06 has just cut it (one clamping, one zero, one tool:
    # the bar's width, placement and zero error are gone from that gap), and
    # clear of the widest raw bar's face besides. Past the levels already cut
    # it comes down at descent_feed_mm; the top level, which has none, and the
    # last SAFE_MM over each floor stay at the cutting feed (#4727, owner
    # 2026-12-21: the cutting feed wherever clearance is not proven).
    _agree(plan, "descent_slow_mm", SAFE_MM)
    cut_to: float | None = None
    # The walls and bosses are finished to the lug top in one pass before the
    # levels below it: those reach into the corners beside the bosses, where
    # the wall above must not still stand at its allowance. Then the walls,
    # bosses and lugs in one pass at the floor; both conventional.
    for deep_level, levels_, bottom_ in ((False, shallow, lug_z), (True, deeper, pocket_z)):
        for z in levels_:
            for x in [*columns, -(share_half - e)]:
                if cut_to is None:
                    bp.plunge(x, share_out, z)
                else:
                    bp.descend(x, share_out, cut_to, z)
                if x in columns:
                    bp.line(x, y_end(x, deep_level, e))
                else:
                    contour(deep_level, e, r + CORNER_LEAVE_MM)
                bp.up()
            cut_to = z
        bp.plunge(-(share_half - r), share_out, bottom_)
        contour(deep_level, r)
        bp.up()
    bp.lines.append(f"G0 Z{_f(CLAMP_RISE_MM)}")
    outer.lines += bp.lines
    bp = outer
    bar_stock = ((-raw, raw), (-bar_w, 0.0), (-bar_t, 0.0))
    jobs.append({**em_job("end_bar", "end bar", bp.lines, bar_stock), "descent": p["descent_feed_mm"]})
    name = "fr-harmonic-base-06-end-bar"
    standard(name, 0.0, ["em-3-8"], [[em_rpm]], bar_bottom)
    # The bar is deeper than the end mill's flutes: no feed move meets more
    # stock above its end than the flutes reach (the shank cuts nothing),
    # and no plunge enters stock faster than the plunge feed.
    expect.append([name, "engagement", {"stock": bar_stock, "radius": r, "max_radial": None,
                                        "max_axial": shop_tool["em-3-8"]["flute_length_mm"], "cell": 0.1,
                                        "plunge_feed": em_plunge}])
    # The share's finish meets only its declared stock: finish_wall_mm, and
    # where a move ends in an inside corner, twice CORNER_LEAVE_MM of travel
    # across the cutter's front, averaged like the rest over engagements'
    # _RATE_MM. The arcs round the lugs' corners get the same: they turn on
    # the corner itself, where engagements divides by a turn near no radius.
    # One check a move, its window the move's own ends (the last rough level
    # runs at the same Z, its ends outside every one), its stock the bar
    # within a cutter's width of it.
    import _gcode

    for deep_level, z in ((False, lug_z), (True, pocket_z)):
        nodes = share_nodes(deep_level, r)
        for (start, _c, _i), (end, centre, inside) in zip(nodes, nodes[1:]):
            window = tuple((_r(min(pair)), _r(max(pair))) for pair in zip(start, end))
            near = tuple((max(lo, a - d_em), min(hi, b + d_em)) for (lo, hi), (a, b) in zip(bar_stock, window))
            corner = 2 * CORNER_LEAVE_MM * d_em / _gcode._RATE_MM if inside or centre else 0.0
            expect.append([name, "engagement", {
                "stock": (*near, bar_stock[2]), "radius": r, "z": _r(z), "cut": "conventional",
                "window": window, "max_radial": fw + corner, "cell": 0.1,
            }])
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

    # ---------------------------------------------------------- 07-08 / 18-19 underside
    # Written over the near band (Y to rough_overlap_mm past the middle: the
    # jack under each end bar at the first span's toe holds its end within
    # 1 in), posted turned
    # end for end: the band toward the column. Each in two spans along Y
    # (span_split_mm), a file each: the far span while the clamps hold the
    # end bars in front of it, the near span once they are moved onto the far
    # one. Only the end bars' rows and the outline's ends meet the clamps: the
    # wall's rows (and the chamfer's far side) all go in the far span.
    split = p["span_split_mm"]
    under_overlap = p["rough_overlap_mm"]

    def underside(half_x: float, half_y: float, inner_y: float, inner_x: float, tops: list[float], z_top: float, far: bool) -> list[str]:
        up_ = Path(z_top + CLAMP_RISE_MM, z_top)
        for z in tops:
            rows = _rows(-half_y, under_overlap, p["face_stepover_mm"])
            wall_rows = [y for y in rows if y - r < -inner_y] if far else []
            end_rows = [y for y in rows if y - r >= -inner_y and (y <= -split) == far]
            if wall_rows:
                _face(up_, -(half_x + r + LEAD_MM), half_x + r + LEAD_MM, wall_rows, z)
            if end_rows:
                _face(up_, -(half_x + r + LEAD_MM), -inner_x, end_rows, z)
                _face(up_, half_x + r + LEAD_MM, inner_x, end_rows, z)
        return _turned(up_.lines)

    welded_y = p["welded_wall_face_mm"]
    under_top = p["under_high_max_mm"]
    tops = _levels(p["under_start_mm"], ff, p["under_level_mm"] + 1e-6)
    _agree(plan, "under_start_mm", under_top)
    under_stock = ((-welded_end, welded_end), (-welded_y, welded_y), (0.0, under_top))
    for far, key in ((True, "under_rough"), (False, "under_rough_near")):
        lines = underside(welded_end, p["end_bar_length_mm"] / 2, welded_y - wall_t, p["welded_x_mm"] / 2 - p["end_bar_width_mm"], tops, under_top, far)
        jobs.append(em_job(key, "underside rough" + ("" if far else ", near span"), lines, under_stock))
    standard("fr-harmonic-base-07-under-rough-far", under_top, ["em-3-8"], [[em_rpm]], ff)
    standard("fr-harmonic-base-08-under-rough-near", under_top, ["em-3-8"], [[em_rpm]], ff)

    pocket_half_y = f["pocket"]["width_nominal"] / 2
    fin_stock = ((-flange[0], flange[0]), (-flange[1], flange[1]), (0.0, ff))
    for far, key in ((True, "under_finish"), (False, "under_finish_near")):
        lines = underside(flange[0], flange[1], pocket_half_y, deck[0], [0.0], ff, far)
        jobs.append(em_job(key, "underside finish" + ("" if far else ", near span"), lines, fin_stock))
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

    under_leg_z = -(leg_under + CHAMFER_TIP_MM)
    under_lead = flange[0] + CHAMFER_TIP_MM + 3.0
    cp = Path(ff + CLAMP_RISE_MM, 0.0)
    _rrect_band(cp, *flange, CHAMFER_TIP_MM, under_overlap, "B", under_leg_z, under_lead, y_from=split)
    jobs.append(chamfer_job("under_chamfer", "underside rim chamfer", cp.lines, fin_stock))
    cp = Path(ff + CLAMP_RISE_MM, 0.0)
    _end_legs(cp, flange[0], CHAMFER_TIP_MM, under_overlap, split, under_leg_z, under_lead)
    jobs.append(chamfer_job("under_chamfer_near", "underside rim chamfer, near span", cp.lines, fin_stock))
    for name in ("fr-harmonic-base-18-under-finish-far", "fr-harmonic-base-19-under-finish-near"):
        standard(name, ff, ["em-3-8", "chamfer"], [[em_rpm], [ch_rpm]], under_leg_z)

    # ---------------------------------------------------------- 09-11 rough top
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

    # The rough top's band runs only rough_overlap_mm past the middle: the
    # marks clamping A spots in front of the middle (in the band B cuts)
    # stay clear of A's cutter, and both lie in the reach of each placement.
    rough_overlap = p["rough_overlap_mm"]

    def rough_top(far: bool) -> list[str]:
        """The band toward the column (+Y), its far span (from span_split_mm)
        or its near span (the rest): the end bars' rows and the outlines'
        ends split there, the deck's rows, the plate's rim and the band's two
        corners all in the far span (none reaches the clamps' straps)."""
        tp = Path(plate_top + CLAMP_RISE_MM, plate_top)
        window = (split, math.inf) if far else (-math.inf, split)
        # The end bars first, corners and all (to their welded ends' full
        # length): every later pass that starts over them then plunges into air.
        _face_band(tp, lead, deck[0] + ff + r, -bar_half, rough_overlap, p["face_stepover_mm"], land + ff, True, window)
        if far:
            for z in _levels(plate_top, deck_top + ff, p["top_level_mm"] + 1e-6):  # the deck
                _face_band(tp, deck[0] + r + LEAD_MM, None, -plate_half_w, rough_overlap, p["face_stepover_mm"], z, True)
            rim = deck[1] + ff + r
            for z in _levels(deck_top + ff, land + ff, p["top_level_mm"] + 1e-6):  # the plate's rim past the deck's sides
                # From beyond the welded ends, over the faced end bars: the
                # facing rows' scallops at their inner ends would meet a plunge there.
                _face(tp, -lead, lead, [rim], z)
        rings = [(deck, deck_top + ff, land + ff, [ff + r], p["top_level_mm"])]
        rings += [(outline, top, bottom, offsets(outline)[0], p["rough_level_max_mm"])
                  for outline, top, bottom in ((pad, pad_top, flange_top + ff), (flange, flange_top + ff, past))]
        for i, (outline, top, bottom, offs, level) in enumerate(rings):
            if far and i == 1:
                # The pad's and the flange's sides: the band's two corners
                # first, every level, then each level's rings round the band.
                corner_arcs(tp, "B")
            for z in _levels(top, bottom, level + 1e-6):
                for off in offs:
                    if far:
                        _rrect_band(tp, *outline, off, rough_overlap, "B", z, lead, y_from=split)
                    else:
                        _end_legs(tp, outline[0], off, rough_overlap, split, z, lead)
        return tp.lines

    stock_top = ((-welded_end, welded_end), (-welded_y, welded_y), (-ff, plate_top))
    # One pair of files for both clampings: each cuts the band toward the column.
    jobs.append(em_job("top_rough", "top rough, the band toward the column, far span", rough_top(True), stock_top))
    jobs.append(em_job("top_rough_near", "top rough, near span", rough_top(False), stock_top))
    spot_rpm = float(next(op["rpm"] for s in plan["setups"] for op in s.get("operations", ()) if op.get("tool") == "spot"))
    spot_feed = p["spot_feed_mm"]

    def spot_job(key: str, label: str, lines_: list[str], stock: tuple) -> dict[str, Any]:
        return {"key": key, "tool": "spot", "label": label, "lines": lines_, "stock": stock, "shape": "drill",
                "dia": CENTRE_DRILL["body_mm"], "rpm": spot_rpm, "feed": spot_feed, "plunge": spot_feed, "tip_angle": CENTRE_DRILL["point_deg"]}

    # Clamping A's two marks, in front of the middle where A does not cut;
    # B, turned end for end, finds them behind its middle and re-picks on them.
    mp = Path(plate_top + CLAMP_RISE_MM, plate_top)
    mark_z = plate_top - _spot_depth(p["mark_dia_mm"])
    marks = [(-p["mark_x_mm"], -p["mark_y_mm"]), (p["mark_x_mm"], -p["mark_y_mm"])]
    if p["mark_y_mm"] - p["mark_dia_mm"] / 2 < rough_overlap + r + LEAD_MM:
        raise ValueError("the marks lie under clamping A's rough cut")
    for x, y in marks:
        mp.drill(x, y, plate_top, mark_z, None)
    jobs.append(spot_job("marks", "centre-drill marks", mp.lines, stock_top))
    name = "fr-harmonic-base-09-marks"
    standard(name, plate_top, ["spot"], [[spot_rpm]], mark_z)
    expect.append([f"{name}@0", "holes", {"centres": [list(m) for m in marks], "z_bottom": _r(mark_z)}])
    rough_files = ("fr-harmonic-base-10-top-rough-far", "fr-harmonic-base-11-top-rough-near")
    for name in rough_files:
        standard(name, plate_top, ["em-3-8"], [[em_rpm]], past)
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
    for program in (f"{name}@0" for name in rough_files):
        expect += [
            [program, "engagement", {"stock": weld_stock, "radius": r, "max_radial": None,
                                     "max_axial": p["rough_level_max_mm"], "tops": weld_tops, "cell": 0.5,
                                     "plunge_feed": em_plunge}],
            [program, "engagement", {"stock": weld_stock, "radius": r, "max_radial": woc, "rate": 2.0,
                                     "z": ring_levels, "min_length": 20.0, "tops": weld_tops, "cell": 0.25}],
            [program, "keep_out", {"radius": r, "boxes": finished, "circles": corners}],
        ]

    # ---------------------------------------------------------- 12-17 finish top
    rough_top_z = deck_top + ff

    def finish_top(far: bool) -> list[str]:
        """The band toward the column, its far span or its near span (as the
        rough top): the deck's rows and the land's rim row in the far span."""
        tp = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
        window = (split, math.inf) if far else (-math.inf, split)
        rim = deck[1] + r
        if far:
            _face_band(tp, deck[0] + r + LEAD_MM, None, -deck[1], ymax, p["face_stepover_mm"], deck_top, True)
            _face(tp, -(pad[0] + r + LEAD_MM), pad[0] + r + LEAD_MM, [rim], land)
        _face_band(tp, pad[0] + r + LEAD_MM, deck[0] + r, -rim, ymax, p["face_stepover_mm"], land, True, window)
        lead_f = flange[0] + ff + r + LEAD_MM
        for outline, z in ((deck, land), (pad, flange_top), (flange, past)):
            if far:
                _rrect_band(tp, *outline, r, ymax, "B", z, lead_f, y_from=split)
            else:
                _end_legs(tp, outline[0], r, ymax, split, z, lead_f)
        return tp.lines

    def chamfers(far: bool) -> list[str]:
        cp_ = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
        for (hx, hy, rad), top, leg in ((flange, flange_top, leg_top), (pad, land, leg_top), (deck, deck_top, leg_deck)):
            z, lead_c = top - (leg + CHAMFER_TIP_MM), hx + CHAMFER_TIP_MM + 3.0
            if far:
                _rrect_band(cp_, hx, hy, rad, CHAMFER_TIP_MM, ymax, "B", z, lead_c, y_from=split)
            else:
                _end_legs(cp_, hx, CHAMFER_TIP_MM, ymax, split, z, lead_c)
        return cp_.lines

    stock_fin = ((-flange[0] - ff, flange[0] + ff), (-flange[1] - ff, flange[1] + ff), (-ff, rough_top_z))
    # One pair of files for both clampings, the band toward the column.
    jobs.append(em_job("top_finish", "top finish, the band toward the column, far span", finish_top(True), stock_fin))
    jobs.append(chamfer_job("top_chamfer", "top chamfers, far span", chamfers(True), stock_fin))
    jobs.append(em_job("top_finish_near", "top finish, near span", finish_top(False), stock_fin))
    jobs.append(chamfer_job("top_chamfer_near", "top chamfers, near span", chamfers(False), stock_fin))
    for name in ("fr-harmonic-base-12-top-finish-far", "fr-harmonic-base-13-top-finish-near"):
        standard(name, rough_top_z, ["em-3-8", "chamfer"], [[em_rpm], [ch_rpm]], past)

    # Holes, each clamping its own band's, after that band's finish: every
    # one wholly on the deck it has just finished.
    covered = ymax + r
    for tag, (x, y) in (*holes_a.items(), *holes_b.items()):
        if y - f["seat_c1"]["nominal_dia"] / 2 < -covered:
            raise ValueError(f"{tag} is not on its clamping's finished deck")
    tip = deck_top - p["deck_drill_mm"]
    d43, d7 = shop_tool["drill-43"]["diameter_mm"], shop_tool["drill-7"]["diameter_mm"]
    if not f["seat_b1"]["dia"][0] - PLAN_TOL_MM <= d43 <= f["seat_b1"]["dia"][1]:
        raise ValueError("#43 outside B1's tap-drill band")
    for key in ("seat_c1", *(f"ref_hole_r{n}" for n in (1, 2))):
        if not f[key]["dia"][0] - PLAN_TOL_MM <= d7 <= f[key]["dia"][1]:
            raise ValueError(f"#7 outside {f[key]['tag']}'s drilled band")
    if tip + _point(d7) > pocket_depth:  # the pocket ceiling, Z0 the underside
        raise ValueError("the #7's full diameter does not reach the pocket ceiling")
    rpm_of = {op.get("tool"): float(op["rpm"]) for s in plan["setups"] for op in s.get("operations", ()) if "rpm" in op}

    def drill_job(key: str, tool: str, label: str, lines_: list[str], feed: float) -> dict[str, Any]:
        return {"key": key, "tool": tool, "label": label, "lines": lines_, "stock": stock_fin, "shape": "drill",
                "dia": shop_tool[tool]["diameter_mm"], "rpm": rpm_of[tool], "feed": feed, "plunge": feed, "tip_angle": DRILL_POINT_DEG}

    def spots(key: str, label: str, here: dict[str, tuple[float, float]]) -> list[list[float]]:
        sp_ = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
        centres = []
        for tag, (x, y) in here.items():
            bottom = deck_top - _spot_depth(p["b1_spot_dia_mm"] if tag == "B1" else p["mark_dia_mm"])
            sp_.drill(x, y, deck_top, bottom, None)
            centres.append([_r(x), _r(y), _r(bottom)])
        jobs.append(spot_job(key, label, sp_.lines, stock_fin))
        return centres

    def sevens(key: str, label: str, tags: tuple[str, ...], here: dict[str, tuple[float, float]]) -> None:
        cdr = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
        for tag in tags:
            cdr.drill(*here[tag], deck_top, tip, p["c_peck_mm"])
        jobs.append(drill_job(key, "drill-7", label, cdr.lines, p["c_feed_mm"]))

    order_a = ("C1", "C3", "C5", "R2", "R1")
    centres_a = spots("spots_a", "spot C1, C3, C5, R1, R2", holes_a)
    sevens("drill_a", "drill C1, C3, C5, R1, R2", order_a, holes_a)
    name = "fr-harmonic-base-14-holes-a"
    standard(name, rough_top_z, ["spot", "drill-7"], [[spot_rpm], [rpm_of["drill-7"]]], tip)
    expect += [
        [f"{name}@0", "holes", {"centres": centres_a, "z_bottom": 0.0}],
        [f"{name}@1", "holes", {"centres": [list(holes_a[t]) for t in order_a], "z_bottom": _r(tip)}],
    ]
    centres_b = spots("spots_b", "spot B1, C2, C4", holes_b)
    b1 = Path(rough_top_z + CLAMP_RISE_MM, rough_top_z)
    b1.drill(*holes_b["B1"], deck_top, tip, p["b1_peck_mm"])
    jobs.append(drill_job("b1_drill", "drill-43", "drill B1", b1.lines, p["b1_feed_mm"]))
    sevens("drill_b", "drill C2, C4", ("C2", "C4"), holes_b)
    name = "fr-harmonic-base-16-holes-b"
    standard(name, rough_top_z, ["spot", "drill-43", "drill-7"],
             [[spot_rpm], [rpm_of["drill-43"]], [rpm_of["drill-7"]]], tip)
    expect += [
        [f"{name}@0", "holes", {"centres": centres_b, "z_bottom": 0.0}],
        [f"{name}@1", "holes", {"centres": [list(holes_b["B1"])], "z_bottom": _r(tip)}],
        [f"{name}@2", "holes", {"centres": [list(holes_b[t]) for t in ("C2", "C4")], "z_bottom": _r(tip)}],
    ]

    # Hand-tap stops: the guide over the hole, the controller Idle.
    def tap_stop(key: str, name_: str, tag: str, what: str, at: tuple[float, float]) -> None:
        x, y = at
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

    tap_stop("tap_c1", "fr-harmonic-base-15-c-tap", "C1", "1/4-20", holes_a["C1"])
    tap_stop("tap_b1", "fr-harmonic-base-17-b1-tap", "B1", "4-40", holes_b["B1"])

    # ---------------------------------------------------------- 20 cross seats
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
    name = "fr-harmonic-base-20-cross"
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

    # ---------------------------------------------------------- 21-24 sockets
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
    socket_xy = {tag: (sockets[tag]["at"][0], -sockets[tag]["at"][2]) for tag in ("A2", "A4")}
    socket_xy |= {tag: (-sockets[tag]["at"][0], sockets[tag]["at"][2]) for tag in ("A1", "A3")}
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
        park_x = -math.copysign(SOCKET_PARK_X_MM, socket_xy[tag][0])
        for n in range(1, SOCKET_CIRCLES):
            manual[f"{tag}_stop{n}"] = {
                "tool": numbers["em-3-8"],
                "label": names["em-3-8"],
                "setting": "SPINDLE STAYS OFF",
                "gcode": [
                    f"G0 Z{_f(socket_top + CLAMP_RISE_MM)}",
                    f"G0 X{_f(park_x)} Y0.0000",
                    "M5",
                    f"%msg PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED (CUTTER PARKED 14.00 INBOARD). TRY THE MHA-FR-03 TUBE IN {tag}. SLIDES IN BY HAND, NO ROCK:"
                    " RESET, NEXT FILE. TIGHT: SPINDLE ON, CYCLE START (THE NEXT CIRCLE)",
                    "M0",
                ],
            }
            cp2 = Path(socket_top + CLAMP_RISE_MM, socket_top)
            circle(cp2, sizes[n])
            jobs.append(em_job(f"{tag}_circle{n + 1}", f"socket {tag} circle {n + 1}", cp2.lines, stock_s))
        name = f"fr-harmonic-base-{21 + i:02d}-socket-{tag.lower()}"
        standard(name, socket_top, ["em-3-8"], [[em_rpm]], floor, pauses=stops, at=[(park_x, 0.0)] * stops, spindle_off=True)

    # Every band job stays on the band toward the column, at most its
    # overlap in front of the middle (where the other half's clamps stand).
    by_key = {j["key"]: j for j in jobs}
    for key, overlap in (("top_rough_near", rough_overlap), ("top_finish_near", ymax), ("top_chamfer_near", ymax),
                         ("under_rough_near", under_overlap), ("under_finish_near", under_overlap), ("under_chamfer_near", under_overlap)):
        lo, _hi = _y_extent(by_key[key]["lines"])
        if -lo > overlap + 1e-6:
            raise ValueError(f"{key} runs to {-lo:.3f} in front of the middle, over its band's {overlap:.3f}")

    # The clampings on the table (cam_nc holds each to the mill's travel and
    # to the spindle's reach on the table, cnc.toml cnc.pm-30mv): the files
    # each runs, the probe touches and jog checks the plan makes there (G54
    # Y), where the plan puts G54 Y0 (mm back from the table's front edge)
    # and the rear-most Y of what stands on the table (the part's face
    # toward the column: blocks, clamps and studs all stand in front of it).
    # Probe touches: the ball's centre at the face plus its radius
    # and the start's PROBE_START_MM clear.
    touch = p["probe_radius_mm"] + PROBE_START_MM
    # The WP-500's body (R .83) clears only what stands at most .80 over the
    # ball (#4222). Deck up, Setup 10 sets Y on the deck plate's milled far
    # edge at Z2.0000 (lower, the plate stands .25 inboard over the far
    # wall) and Setup 12 on the rough pad's faces at Z1.3000 (the flange's
    # stand under the pad's lands); both touch the ends at Y2.5000, behind
    # the front T-slot clamps' straps, and the table 3 in behind the middle.
    _agree(plan, "plate_half_width_mm", p["plate_width_mm"] / 2)
    pad_rough = (pad[0] + ff, abs(pad[1]) + ff)
    _agree(plan, "pad_rough_half_mm", pad_rough[1])
    # Deck down, Setup 13 sets Y on the finished flange's far face.
    _agree(plan, "flange_half_mm", flange[1])
    for key, side in (("pad_rough_probe_min_mm", -1.0), ("pad_rough_probe_max_mm", 1.0)):
        _agree(plan, key, 2 * pad_rough[0] + side * 0.254)
    deck_up_touches = [2.5 * IN, 3 * IN]
    # R1/R2's four touches (toward -Y and +Y among them) in clamping B; A,
    # turned end for end, visits the same walls negated.
    ref_wall = f["ref_hole_r1"]["nominal_dia"] / 2 - p["probe_radius_mm"]
    ref_reach = [y + side * ref_wall for _x, y in refs_b.values() for side in (-1.0, 1.0)]

    def socket_offsets(tags: tuple[str, ...]) -> dict[str, tuple[float, float, float]]:
        return {f"fr-harmonic-base-{21 + ('A2', 'A4', 'A1', 'A3').index(t):02d}-socket-{t.lower()}": (*socket_xy[t], 0.0) for t in tags}

    # Setup 14 (file 20, once per face): the frame on its flange on the
    # table, its underside (Y0) against two 1 x 2 uprights on edge (2 in
    # along Y, 1 in along X), each bolted through the drilled leg of a 4 in
    # angle plate standing beside a flange end, the leg's face
    # cross_plate_gap_mm outside it and the foot pointing out along X under
    # one step clamp from the middle T-slot. The webbed ends of the LMS 5386
    # leave nothing to rest across a foot, so the frame stands on the table
    # and its heights do not depend on the plates (owner ruling (Pedro)
    # 2026-12-09, confirming the angle plates beside the frame's ends, feet
    # out along X; #2144).
    # Each plate centred on its upright along Y (the drilled leg's holes
    # centred along it): its 4 in reach back to 3.00 behind Y0, the rear-most
    # thing unless the C-clamp's fixed arm behind the upright reaches farther.
    cross_out = flange[0] + p["cross_plate_gap_mm"]
    cross_rear = max(IN + 2 * IN, 2 * IN + p["cross_clamp_arm_mm"])
    _agree(plan, "cross_y0_table_mm", p["tslot_middle_mm"] - IN)
    # The C-clamp midway between the upright's inner side and the land's
    # end (the pad's), its pads at least 1/4 in on each.
    cross_clamp = (cross_out - IN + pad[0]) / 2
    _agree(plan, "cross_clamp_x_mm", cross_clamp)
    if pad[0] - cross_clamp < IN / 4:
        raise ValueError("the cross seats' C-clamp has under 1/4 in of both the upright and the land")
    # The frame centred on the table: the plates, 4 in, and the step clamps
    # past their feet's ends fit its length.
    if cross_out + 4 * IN + p["cross_strap_out_mm"] > p["table_x_mm"] / 2:
        raise ValueError("the cross seats' plates and step clamps reach past the table's ends")
    # Its touches: the flange's ends toward ∓X (from PROBE_START_MM outside),
    # the ball 1/4 in out from the uprights; the land toward +Y; Z at Y-1.
    cross_touch_x = flange[0] + touch
    cross_reach = {"x": [-cross_touch_x, cross_touch_x], "y": [-IN / 4, -(p["land_height_mm"] + touch), -IN]}

    clampings = [
        {"name": "01, 02 plate (each run)", "jog": "plate", "programs": ["fr-harmonic-base-01-plate", "fr-harmonic-base-02-plate-ends"],
         "reach": {"y": [touch, -p["plate_probe_y_mm"]]}, "table_y0_mm": p["plate_y0_table_mm"], "rear_mm": 0.0},
        {"name": "07, 08, 18, 19 underside (each run)", "jog": "under",
         "programs": ["fr-harmonic-base-07-under-rough-far", "fr-harmonic-base-08-under-rough-near",
                      "fr-harmonic-base-18-under-finish-far", "fr-harmonic-base-19-under-finish-near"],
         "reach": {"y": [welded_y + touch]}, "table_y0_mm": p["under_y0_table_mm"], "rear_mm": bar_half},
        {"name": "09-11 rough top A", "jog": "rough_a", "programs": ["fr-harmonic-base-09-marks", *rough_files],
         "reach": {"y": [p["plate_width_mm"] / 2 + touch, *deck_up_touches]}, "table_y0_mm": p["rough_y0_table_mm"], "rear_mm": bar_half},
        {"name": "10, 11 rough top B", "jog": "rough_b", "programs": list(rough_files),
         "reach": {"y": [p["mark_y_mm"] - (p["mark_dia_mm"] / 2 - p["probe_radius_mm"]), welded_y + touch]},
         "table_y0_mm": p["rough_y0_table_mm"], "rear_mm": bar_half},
        {"name": "12-15 finish top A", "jog": "finish_a",
         "programs": ["fr-harmonic-base-12-top-finish-far", "fr-harmonic-base-13-top-finish-near", "fr-harmonic-base-14-holes-a", "fr-harmonic-base-15-c-tap"],
         "reach": {"y": [pad_rough[1] + touch, *deck_up_touches]}, "table_y0_mm": p["finish_y0_table_mm"], "rear_mm": flange[1] + ff},
        {"name": "12, 13, 16, 17 finish top B", "jog": "finish_b",
         "programs": ["fr-harmonic-base-12-top-finish-far", "fr-harmonic-base-13-top-finish-near", "fr-harmonic-base-16-holes-b", "fr-harmonic-base-17-b1-tap"],
         "reach": {"y": [*ref_reach, abs(pad[1]) + touch]}, "table_y0_mm": p["finish_y0_table_mm"], "rear_mm": flange[1] + ff},
        {"name": "21, 22 sockets A", "jog": "socket_a", "programs": ["fr-harmonic-base-21-socket-a2", "fr-harmonic-base-22-socket-a4"],
         "offsets": socket_offsets(("A2", "A4")), "reach": {"y": [*(-y for y in ref_reach), 3 * IN]}, "table_y0_mm": p["socket_y0_table_mm"], "rear_mm": flange[1]},
        {"name": "23, 24 sockets B", "jog": "socket_b", "programs": ["fr-harmonic-base-23-socket-a1", "fr-harmonic-base-24-socket-a3"],
         "offsets": socket_offsets(("A1", "A3")), "reach": {"y": ref_reach}, "table_y0_mm": p["socket_y0_table_mm"], "rear_mm": flange[1]},
        {"name": "20 cross seats (each face)", "jog": "cross", "programs": ["fr-harmonic-base-20-cross"],
         "reach": cross_reach, "table_y0_mm": p["cross_y0_table_mm"], "rear_mm": cross_rear},
    ]
    # Each clamping's jog check, printed before its first file: the lowest
    # and highest G54 Y it takes the spindle to (its files' moves, each in
    # its work offset, and its touches), so the operator finds a placement
    # the mill cannot reach before cutting.
    sections = dict(PROGRAMS)
    for clamping in clampings:
        ys = [float(y) for y in clamping["reach"]["y"]]
        for program in clamping["programs"]:
            dy = clamping.get("offsets", {}).get(program, (0.0, 0.0, 0.0))[1]
            for sec in sections[program]:
                for key in (sec,) if isinstance(sec, str) else sec:
                    lines = by_key[key]["lines"] if key in by_key else manual[key]["gcode"]
                    ys += [y + dy for y in _ys(lines)]
        # Printed as sizes, the plan writing each sign.
        _agree(plan, f"{clamping['jog']}_jog_lo_mm", abs(min(ys)))
        _agree(plan, f"{clamping['jog']}_jog_hi_mm", abs(max(ys)))
    # The band files' clamps: toes from the front T-slot for the far span's
    # file, from the middle one for the near span's, each clear of the span
    # it holds off (half the strap's width, 11.4 mm at most, and the cutter's
    # radius).
    for setup in ("under", "rough", "finish"):
        y0 = p[f"{setup}_y0_table_mm"]
        _agree(plan, f"{setup}_toe1_mm", p["tslot_front_mm"] - y0)
        _agree(plan, f"{setup}_toe2_mm", p["tslot_middle_mm"] - y0)
        if p[f"{setup}_toe1_mm"] + 11.43 + r > p["span_split_mm"] or p[f"{setup}_toe2_mm"] - 11.43 - r < p["span_split_mm"]:
            raise ValueError(f"{setup}: a span's toes reach past span_split_mm into the span cut under them")

    import _cam_fixtures

    # Workholding solids for all 22 cutting programs (table + blocks + step clamps):
    # LMS 1268 clamps stand under CLAMP_RISE_MM (1.5 in) above their seat; model
    # stud/nut tops at CLAMP_TOP_MM = 1.25 in so CLAMP_RISE_MM rapids clear honestly.
    clamp_top = 1.25 * IN
    bh2 = p["block_height_mm"]
    bh1 = p["bar_block_height_mm"]
    bh3 = p["deck_block_mm"]
    plate_base_solids = [
        _cam_fixtures.table(-(plate_t + bh2)),
        *(
            _cam_fixtures.box(
                f"back block {k}",
                (cx - 1.5 * IN, cx + 1.5 * IN),
                (-(p["plate_block_near_mm"] + IN), -p["plate_block_near_mm"]),
                (-(plate_t + bh2), -plate_t),
            )
            for k, cx in enumerate((0.0, -p["plate_block_x_mm"], p["plate_block_x_mm"]), 1)
        ),
        *(
            _cam_fixtures.box(
                f"front block {k}",
                (cx - 0.5 * IN, cx + 0.5 * IN),
                (-(p["plate_block_front_mm"] + 3 * IN), -p["plate_block_front_mm"]),
                (-(plate_t + bh2), -plate_t),
            )
            for k, cx in enumerate((-p["plate_far_block_x_mm"], p["plate_far_block_x_mm"]), 1)
        ),
    ]
    # Setup 2: two step clamps from studs beyond the plate ends; 01-plate over
    # the back blocks (middle T-slot), 02-plate-ends over the front blocks (front T-slot).
    plate_half_x = by_key["plate"]["stock"][0][1]
    plate_01_solids = plate_base_solids + [
        *_cam_fixtures.step_clamp(0, IN, -plate_half_x, -1.0, -(p["plate_block_near_mm"] + 0.5 * IN), 0.0, clamp_top),
        *_cam_fixtures.step_clamp(0, IN, plate_half_x, 1.0, -(p["plate_block_near_mm"] + 0.5 * IN), 0.0, clamp_top),
    ]
    plate_02_solids = plate_base_solids + [
        *_cam_fixtures.step_clamp(0, IN, -plate_half_x, -1.0, -(p["plate_block_front_mm"] + 1.5 * IN), 0.0, clamp_top),
        *_cam_fixtures.step_clamp(0, IN, plate_half_x, 1.0, -(p["plate_block_front_mm"] + 1.5 * IN), 0.0, clamp_top),
    ]

    def _strip_solids(centers: tuple[float, ...], thick: float, width: float, toe_on: float = _cam_fixtures.TOE_ON_MM) -> list[dict[str, Any]]:
        y_front = -(width - p["strip_block_back_mm"])
        sols = [
            _cam_fixtures.table(-(thick + bh2)),
            *(
                _cam_fixtures.box(
                    f"1-2-3 block {k}",
                    (cx - 1.5 * IN, cx + 1.5 * IN),
                    (y_front, y_front + IN),
                    (-(thick + bh2), -thick),
                )
                for k, cx in enumerate(centers, 1)
            ),
        ]
        # Setups 3-4: one step clamp from the back T-slot (+Y) over each block.
        for cx in centers:
            sols += _cam_fixtures.step_clamp(1, IN, 0.0, 1.0, cx, 0.0, clamp_top, toe_on=toe_on)
        return sols

    wall_solids = _strip_solids((0.0, -p["strip_block_x_mm"], p["strip_block_x_mm"]), plate_t, by_key["wall"]["stock"][1][1] - by_key["wall"]["stock"][1][0])
    long_rib_solids = _strip_solids(
        (-p["long_rib_block_x_mm"], -p["long_rib_inner_block_x_mm"], p["long_rib_inner_block_x_mm"], p["long_rib_block_x_mm"]),
        by_key["long_rib"]["stock"][2][1] - by_key["long_rib"]["stock"][2][0],
        by_key["long_rib"]["stock"][1][1] - by_key["long_rib"]["stock"][1][0],
    )
    cross_rib_solids = _strip_solids(
        (-p["cross_rib_block_x_mm"], p["cross_rib_block_x_mm"]),
        by_key["cross_rib"]["stock"][2][1] - by_key["cross_rib"]["stock"][2][0],
        by_key["cross_rib"]["stock"][1][1] - by_key["cross_rib"]["stock"][1][0],
    )
    end_bar_centers = (0.0, -p["bar_block_x_mm"], p["bar_block_x_mm"])
    end_bar_solids = [
        _cam_fixtures.table(-(bar_t + bh1)),
        *(
            _cam_fixtures.box(
                f"1-2-3 block {k}",
                (cx - 1.5 * IN, cx + 1.5 * IN),
                (-2 * IN, 0.0),
                (-(bar_t + bh1), -bar_t),
            )
            for k, cx in enumerate(end_bar_centers, 1)
        ),
        *(
            s
            for cx in end_bar_centers
            # Back T-slot sits 1.25 in behind the 2.50 in bar centred over the middle T-slot.
            for s in _cam_fixtures.step_clamp(1, 1.25 * IN, 0.0, 1.0, cx, 0.0, clamp_top, toe_on=p["bar_toe_mm"])
        ),
    ]
    # Frame band clamps: two step clamps from studs beyond the welded frame ends
    # (±frame_half_x), toes at X = ±toe_x_mm and Y = toe_y.
    frame_half_x = p["welded_x_mm"] / 2
    frame_toe_on = frame_half_x - p["toe_x_mm"]

    def _frame_band_clamps(
        toe_y: float,
        seat: float,
        dx: float = 0.0,
        dy: float = 0.0,
        *,
        stud_out: float = IN,
    ) -> list[dict[str, Any]]:
        return [
            *_cam_fixtures.step_clamp(0, stud_out, -frame_half_x + dx, -1.0, toe_y + dy, seat, clamp_top, toe_on=frame_toe_on),
            *_cam_fixtures.step_clamp(0, stud_out, frame_half_x + dx, 1.0, toe_y + dy, seat, clamp_top, toe_on=frame_toe_on),
        ]

    # Deck-down (07, 08, 18, 19): 5x 1-2-3 blocks (3 in up) under the deck at -deck_top
    # plus the two end-bar step clamps (front T-slot for far, middle T-slot for near).
    deck_under_z = -deck_top
    under_base_solids = [
        _cam_fixtures.table(deck_under_z - bh3),
        *(
            _cam_fixtures.box(
                f"far deck block {k}",
                (cx - IN, cx + IN),
                (p["plate_half_width_mm"] - 0.1 * IN - IN, p["plate_half_width_mm"] - 0.1 * IN),
                (deck_under_z - bh3, deck_under_z),
            )
            for k, cx in enumerate((0.0, -5 * IN, 5 * IN), 1)
        ),
        *(
            _cam_fixtures.box(
                f"mid deck block {k}",
                (cx - IN, cx + IN),
                (-0.6 * IN, 0.4 * IN),
                (deck_under_z - bh3, deck_under_z),
            )
            for k, cx in enumerate((-5 * IN, 5 * IN), 1)
        ),
    ]
    under_rough_far_solids = under_base_solids + _frame_band_clamps(p["under_toe1_mm"], by_key["under_rough"]["stock"][2][1])
    under_rough_near_solids = under_base_solids + _frame_band_clamps(p["under_toe2_mm"], by_key["under_rough"]["stock"][2][1])
    under_finish_far_solids = under_base_solids + _frame_band_clamps(p["under_toe1_mm"], by_key["under_finish"]["stock"][2][1])
    under_finish_near_solids = under_base_solids + _frame_band_clamps(p["under_toe2_mm"], by_key["under_finish"]["stock"][2][1])

    # Deck-up (09..16, 21..24): 5x 1-2-3 blocks flat (1 in up) under the frame + table.
    # Outer block faces sit clamp_block_out_mm inside the end bars' finished ends (±flange[0]).
    def _deck_up_base(table_z: float, dx: float = 0.0, dy: float = 0.0) -> list[dict[str, Any]]:
        blk_out = flange[0] - p["clamp_block_out_mm"]
        return [
            _cam_fixtures.table(-table_z),
            _cam_fixtures.box("west front block", (-blk_out + dx, -blk_out + 2 * IN + dx), (-p["bar_block_front_mm"] + dy, -p["bar_block_front_mm"] + 3 * IN + dy), (-table_z, 0.0)),
            _cam_fixtures.box("west rear block", (-blk_out + dx, -blk_out + 2 * IN + dx), (5.4 * IN - 3 * IN + dy, 5.4 * IN + dy), (-table_z, 0.0), side_clearance=p["block_clear_mm"]),
            _cam_fixtures.box("east front block", (blk_out - 2 * IN + dx, blk_out + dx), (-p["bar_block_front_mm"] + dy, -p["bar_block_front_mm"] + 3 * IN + dy), (-table_z, 0.0)),
            _cam_fixtures.box("east rear block", (blk_out - 2 * IN + dx, blk_out + dx), (5.4 * IN - 3 * IN + dy, 5.4 * IN + dy), (-table_z, 0.0), side_clearance=p["block_clear_mm"]),
            _cam_fixtures.box("far wall middle block", (-1.5 * IN + dx, 1.5 * IN + dx), (flange[1] - 0.1 * IN - 2 * IN + dy, flange[1] - 0.1 * IN + dy), (-table_z, 0.0)),
        ]

    # Top rough/finish/socket band clamps use 6 in LMS 1268 straps (stud top_stud_out_mm = 2.25 in
    # past the frame end) so the spindle nose clears the studs horizontally at the flange outline.
    # 10-top-rough-far seats on the as-welded end bars at worst-case bar_thick_max_mm
    # (bar_top_max = 49.403 mm; with em_projection_mm = 69.85 mm, spindle nose clears the
    # 19.05 mm strap by 6.43 mm at Z = -1.27 mm); 11-top-rough-near and 12-top-finish-far
    # seat on the roughed land (land + ff = 48.26 mm); 13-top-finish-near seats on the finished
    # land (47.75 mm).
    top_rough_base = _deck_up_base(p["table_z_mm"])
    top_stud_out = p["top_stud_out_mm"]
    if frame_half_x + top_stud_out + _cam_fixtures.STEP_HEEL_MM > p["table_x_mm"] / 2:
        raise ValueError("process.top_stud_out_mm: 6 in top clamps reach past the table's ends")
    bar_top_max = bar_top + (p["bar_thick_max_mm"] - bar_t)
    top_rough_far_solids = top_rough_base + _frame_band_clamps(
        p["rough_toe1_mm"], bar_top_max, stud_out=top_stud_out
    )
    top_rough_near_solids = top_rough_base + _frame_band_clamps(
        p["rough_toe2_mm"], land + ff, stud_out=top_stud_out
    )
    top_finish_far_solids = top_rough_base + _frame_band_clamps(
        p["finish_toe1_mm"], land + ff, stud_out=top_stud_out
    )
    top_finish_near_solids = top_rough_base + _frame_band_clamps(
        p["finish_toe2_mm"], land, stud_out=top_stud_out
    )
    # Narrow 19 mm R8 collet clears the band-clamp straps horizontally (> 9.9 mm),
    # so measure the spindle nose from its bottom face (gauge=0.0 avoids double-counting collar).
    # On 12/13 section 1 (chamfer at Z = 10.68 mm), the R8 steel spindle nose
    # (1.736 in OD, SPINDLE_NOSE_RADIUS_MM) passes beside the clamp straps at Y = span_split_mm,
    # while the 4.24 in quill collar sits 25.41 mm higher, > 8 mm above the stud/nut tops.
    top_em_nose = {
        "projections": {0: p["em_projection_mm"] + p["r8_collet_gauge_mm"]},
        "gauges": {0: 0.0},
    }
    top_finish_nose = {
        "projections": {
            0: p["em_projection_mm"] + p["r8_collet_gauge_mm"],
            1: p["chamfer_projection_mm"] + p["r8_collet_gauge_mm"],
        },
        "gauges": {0: 0.0, 1: 0.0},
        "holder_radii": {1: _cam_fixtures.SPINDLE_NOSE_RADIUS_MM},
    }
    socket_toe_y = p["tslot_front_mm"] - p["socket_y0_table_mm"]
    socket_solids_by_tag = {
        tag: _deck_up_base(p["table_z_finished_mm"], -socket_xy[tag][0], -socket_xy[tag][1])
        + _frame_band_clamps(socket_toe_y, land, -socket_xy[tag][0], -socket_xy[tag][1], stud_out=top_stud_out)
        for tag in SOCKET_TAGS
    }
    cross_solids = [
        _cam_fixtures.table(-p["cross_work_mm"]),
        _cam_fixtures.box("west angle plate", (-cross_out - 4 * IN, -cross_out), (-IN, 3 * IN), (-p["cross_work_mm"], 0.0)),
        _cam_fixtures.box("east angle plate", (cross_out, cross_out + 4 * IN), (-IN, 3 * IN), (-p["cross_work_mm"], 0.0)),
        _cam_fixtures.box("west upright", (-cross_out, -cross_out + IN), (0.0, 2 * IN), (-p["cross_work_mm"], 0.0)),
        _cam_fixtures.box("east upright", (cross_out - IN, cross_out), (0.0, 2 * IN), (-p["cross_work_mm"], 0.0)),
        _cam_fixtures.box("west C-clamp", (-cross_out - 2 * IN, -cross_clamp + 0.5 * IN), (-2 * IN, 2 * IN), (-p["cross_work_mm"], -1.25 * IN)),
        _cam_fixtures.box("east C-clamp", (cross_clamp - 0.5 * IN, cross_out + 2 * IN), (-2 * IN, 2 * IN), (-p["cross_work_mm"], -1.25 * IN)),
    ]
    hb_overrides: dict[str, dict[str, Any]] = {
        "fr-harmonic-base-01-plate": {"solids": plate_01_solids},
        "fr-harmonic-base-02-plate-ends": {"solids": plate_02_solids},
        "fr-harmonic-base-03-wall": {"solids": wall_solids},
        "fr-harmonic-base-04-long-rib": {"solids": long_rib_solids},
        "fr-harmonic-base-05-cross-rib": {"solids": cross_rib_solids},
        "fr-harmonic-base-06-end-bar": {"solids": end_bar_solids},
        "fr-harmonic-base-07-under-rough-far": {"solids": under_rough_far_solids},
        "fr-harmonic-base-08-under-rough-near": {"solids": under_rough_near_solids},
        "fr-harmonic-base-09-marks": {"solids": top_rough_far_solids},
        "fr-harmonic-base-10-top-rough-far": {"solids": top_rough_far_solids, **top_em_nose},
        "fr-harmonic-base-11-top-rough-near": {"solids": top_rough_near_solids, **top_em_nose},
        "fr-harmonic-base-12-top-finish-far": {"solids": top_finish_far_solids, **top_finish_nose},
        "fr-harmonic-base-13-top-finish-near": {"solids": top_finish_near_solids, **top_finish_nose},
        "fr-harmonic-base-14-holes-a": {"solids": top_finish_near_solids},
        "fr-harmonic-base-16-holes-b": {"solids": top_finish_near_solids},
        "fr-harmonic-base-18-under-finish-far": {"solids": under_finish_far_solids},
        "fr-harmonic-base-19-under-finish-near": {"solids": under_finish_near_solids},
        "fr-harmonic-base-20-cross": {
            "solids": cross_solids,
            "holders": {0: _cam_fixtures.HolderKind.R8, 1: _cam_fixtures.HolderKind.ER16, 2: _cam_fixtures.HolderKind.ER16},
            "projections": {0: p["spotface_projection_mm"], 1: p["stub_out_mm"], 2: p["drill_21_out_mm"]},
        },
        "fr-harmonic-base-21-socket-a2": {"solids": socket_solids_by_tag["A2"]},
        "fr-harmonic-base-22-socket-a4": {"solids": socket_solids_by_tag["A4"]},
        "fr-harmonic-base-23-socket-a1": {"solids": socket_solids_by_tag["A1"]},
        "fr-harmonic-base-24-socket-a3": {"solids": socket_solids_by_tag["A3"]},
    }
    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides=hb_overrides,
    )

    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "names": names,
        "numbers": numbers,
        "jobs": jobs,
        "manual": manual,
        "expect": expect,
        "clampings": clampings,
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
        lines = section["lines"]
        if "descent" in section:
            # rt.custom formats only the controller's two feeds; a literal F is in mm/s.
            lines = [line.replace("{descent}", f"{section['descent'] / 60:.6f}") for line in lines]
        ops[section["key"]] = rt.custom(target, tc, section["label"], lines)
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

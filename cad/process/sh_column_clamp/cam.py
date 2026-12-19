"""FreeCAD CAM recipe for the column clamp pair: MHA-SH-01, the front, and
MHA-SH-02, the back, with the bore they share. One recipe for the family
plan beside it (owner rulings 2026-11-24: one plan for both parts, "One
shared CC01-04 set.", "Renumber, so T3 means one drill everywhere on the
sheet.").

``cam_nc.py`` loads this module on the host and calls :func:`context` with,
for each half by its id in the plan (``front``, ``back``), its exported
``features.toml``, its reading of the plan (``_process_plans.part_view``:
the shared ``[parameters]`` under the half's own, and the setups and
operations that name the half or none) and its STEP path, and with the shop.
It then runs :func:`build` inside headless FreeCAD (``freecadcmd``) and
checks the posted G-code against :func:`expectations`.

Each half derives its own programs (``_front_context``, ``_back_context``):
its sizes from its feature export; the blank, skims, face levels, spots,
pecks, the riser, the bore's finish stock, helix pitch and run past and the
pair's holding from the plan's parameters and ``milling_cuts``; cutter
diameters, speeds and feeds from the shop (``shop/``) and the plan's
authored drill settings. Every path is written here (``rt.custom``). Typed
here, because neither record carries them: the #2 centre drill's catalogue
geometry, the twist drills' 118° point, the machine's Z top for the tap
files' retract, the approach, safe and clearance heights, the face overhang
and the vise jaws' depth (keep-out shapes only).

Shared programs: through the outside face a blank is neither half yet, so
both halves derive sh-column-clamp-01-bottom to sh-column-clamp-06-face
(owner ruling 2026-12-18: the back is grown to the front's .685 depth, so
the outside face is cut alike on all six), and :func:`context` refuses to
post unless the two derivations agree move for move and check for check.
They are then posted once (from the front's model; the paths are written,
not read off it). sh-column-clamp-front-11-spot and
sh-column-clamp-front-12-drill are the front's,
sh-column-clamp-back-07-spot to sh-column-clamp-back-15-face-off the back's
and the pair's.

Work stop (owner ruling 2026-11-24: "Yes, use the work stop for X0"): in
every non-pair-bore setup the owned work stop's rod lies between the jaws
against the blank's X0 end (left end in Setups 2-8 and 11; right end, the
front's N, in Setup 9), so later blanks/pairs take no X0 touch-off. The rod
is a keep-out of every such program, with the plan's clearance above its
highest top (``_stop_rod``). Setup 10 (bolted pair) has none.

One tool per file from the outside faces on (owner 2026-12-16: "split / ops
reorganized to allow running same facing op to all 6 blanks before having to
switch from end mill to center drill"): Setup 7 faces all six halves with
the end mill, one file to one depth, then the backs (Setup 8) and the
fronts (Setup 9) run each tool's file on all three before the next tool
goes in. Both halves lie on the same 1-1/4 in parallels from Setup 7
through Setup 9 (rule T-grip takes the setup's lowest cut, the one .685
face), and again in Setup 11.

Tool numbers: each plan tool's ``number``, the same in every file (T1 the
1/2 in end mill, T2 the centre drill, T3 the #9, T4 the #29, T5 the tap
guide); every file's ``tool_changes`` expectation holds its M6 calls to
them.

Route (owner ruling 2026-11-20; plan text in ``plan.toml``): six 3/4 in
square 1018 blanks about 2.0 long. Each vise setup's parallels follow rule
T-grip (owner ruling 2026-12-12: the lowest cut at least 1/8 in over the
jaw tops, on the owned parallel that leaves the least such air; the plan's
Grip note). Lying on 1-1/4 in parallels:
sh-column-clamp-01-bottom skims the bottom face B; with B against the fixed
jaw and the 1/8 in vise rod on a third 1-1/4 in parallel against the moving
jaw, sh-column-clamp-02-mating skims the mating face M square to B; with B
down on two inner 1-3/8 in parallels, M against the fixed jaw and the vise
rod on a third against the raw outside face, sh-column-clamp-03-height faces
the top to the height parallel to B and square to M. Upright on 1/2 in
parallels gripped on machined Top and B with machined M on the left
(plumbed against a 1-2-3 block): sh-column-clamp-04-first-end skims the
first end. On four 1/2 in parallels (both owned pairs, bridging both ground
bed slideways), two blanks stacked front-to-back across Y on machined B and
Top with M flushed left: sh-column-clamp-05-length faces two blanks per
clamping to the 1.890 width. Mating face down on 1-1/4 in parallels
(``riser_height_mm``), the stop at the LEFT end: sh-column-clamp-06-face
faces every blank's outside face to the one depth (.685: a front's drawn
depth, a back's drawn .665 plus the .020 grip offset). The
backs, on the same parallels and zeros: sh-column-clamp-back-07-spot spots
both tap drills, sh-column-clamp-back-08-drill drills both #29,
sh-column-clamp-back-09-tap-1 and sh-column-clamp-back-10-tap-2 bring the
tap guide over each for the 8-32 hand tap. The fronts, the stop moved to
their RIGHT end (N): sh-column-clamp-front-11-spot spots both ear holes,
sh-column-clamp-front-12-drill drills both #9. Each back is then bolted to
its front with their own #8-32 screws and gripped on the two outside faces:
sh-column-clamp-13-pair-bore interpolates the full bore on the split line
(helix down, then a finish and a spring pass at full depth),
sh-column-clamp-14-bore-open opens it .002 on the diameter if the gauge
reads it small. Unbolted, the back alone: sh-column-clamp-back-15-face-off
faces the grip offset (.020) off its mating face.

Work frames (G54), each set in its setup:
- sh-column-clamp-01-bottom to sh-column-clamp-03-height: X0 the left sawn
  end, Y0 the fixed jaw, Z0 the parallels' top.
- sh-column-clamp-04-first-end: X0 the left face (machined M), Y0 the fixed
  jaw (machined Top), Z0 the faced first end.
- sh-column-clamp-05-length: X0 the flushed left faces (M), Y0 the fixed
  jaw (blank 1's B), Z0 the 5/8 in parallels' top (the faced first ends).
- sh-column-clamp-06-face: X0 the LEFT end (the stop), Y0 the fixed jaw (the
  bottom face B against it), Z0 the parallels' top (the mating face).
  sh-column-clamp-back-07-spot to sh-column-clamp-back-10-tap-2: the same
  (the back's LEFT end is its N). sh-column-clamp-front-11-spot and
  sh-column-clamp-front-12-drill: X0 the RIGHT end (the front's N). The
  holes' stations from N and height from B are the drawings'.
- sh-column-clamp-13-pair-bore to sh-column-clamp-14-bore-open: X0 the two
  N ends (flush), Y0 the split line (+Y toward the fixed jaw and the back),
  Z0 the parallels' top (both B faces).
- sh-column-clamp-back-15-face-off: X0 the LEFT end (far end), Y0 the fixed
  jaw (B), Z0 the mating face as it stands after the bore.

Toolpath rules (owner rulings 2026-11-16): faces zigzag (ball screws),
plunges beside the stock at the cutting feed, real G0 above the stock; the
bore climbs (G3, a clockwise spindle) and enters on a helix, never a plunge.
The holes are tapped by hand (FluidNC cannot rigid-tap; owner, Pedro,
2026-11-17), the T-handle wrench's centre hole on the spring point of the
Fisher tap guide in the 1/2 in R8 collet (owner, Pedro, 2026-11-21: "use
https://littlemachineshop.com/products/tap-guide-fisher?variant=45472915226805
on r8 0.5 collet"), spindle off, the operator jogging Z down to push the
point home (as the magnifying clamp). FluidNC refuses jogs while an M0 holds
the program (http://wiki.fluidnc.com/en/features/single_block_mode), so each
tap stop is a file of its own that ends with M30 over its hole.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "sh_column_clamp"
COMMENT = "MHA-SH-01 and MHA-SH-02 column clamp front and back"
# Programs in order, each listing its operation keys. A program whose keys
# are grouped in tuples is one section per group (a FreeCAD Job or a manual
# section), joined at M6 tool changes. A key without a half is cut on every
# blank; ``front.`` and ``back.`` keys are that half's.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("sh-column-clamp-01-bottom", ("bottom_face",)),
    ("sh-column-clamp-02-mating", ("mating_face",)),
    ("sh-column-clamp-03-height", ("top_face",)),
    ("sh-column-clamp-04-first-end", ("first_end",)),
    ("sh-column-clamp-05-length", ("length",)),
    ("sh-column-clamp-06-face", ("outside_face",)),
    ("sh-column-clamp-back-07-spot", ("back.ear_spot",)),
    ("sh-column-clamp-back-08-drill", ("back.ear_drill",)),
    ("sh-column-clamp-back-09-tap-1", ("back.tap_1",)),
    ("sh-column-clamp-back-10-tap-2", ("back.tap_2",)),
    ("sh-column-clamp-front-11-spot", ("front.ear_spot",)),
    ("sh-column-clamp-front-12-drill", ("front.ear_drill",)),
    ("sh-column-clamp-13-pair-bore", ("back.pair_bore",)),
    ("sh-column-clamp-14-bore-open", ("back.bore_open",)),
    ("sh-column-clamp-back-15-face-off", ("back.face_off",)),
)
# Every program loads its own first tool (M6, the tool setter): each setup
# starts on whatever the mill last held, and a hand-tap file is its tool
# change.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task on a vise setup whose parallels break it.
ENFORCE_GRIP = True
# The programs every blank runs, and the operation each posts.
SHARED = {
    "sh-column-clamp-01-bottom": "bottom_face",
    "sh-column-clamp-02-mating": "mating_face",
    "sh-column-clamp-03-height": "top_face",
    "sh-column-clamp-04-first-end": "first_end",
    "sh-column-clamp-05-length": "length",
    "sh-column-clamp-06-face": "outside_face",
}
# The plan's tools the mill runs for each half, called by the plan's own
# ``number`` for each (the saw, the files and the hand tap are not).
FRONT_TOOLS = ("em-half", "spot", "drill-9")
BACK_TOOLS = ("em-half", "spot", "drill-29", "tap-guide")
IN = 25.4
# The Fisher tap guide's overall length, 3 1/8 in (its sellers' size,
# cad/config/shop-equipment/ tools.tap-guide-fisher): the most it stands
# below the collet face, taken off the tap stack for the tap's own reach.
TAP_GUIDE_OAL_MM = 3.125 * IN
# ANSI #2 combined drill and countersink, 60° included: the shop record names
# the tool, not its geometry.
CENTRE_DRILL = {
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "body_mm": 3 / 16 * IN,
    "point_deg": 60.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# The calipers' realistic repeatability, ~.001 in (the shop records it in
# cad/docs/tolerance-gdt-assessment.md's instrument table and
# cad/config/gauge-choice.toml; common.toml's gauges.calipers records only
# the .0005 resolution).
CALIPER_REPEATABILITY_MM = 0.0254
# Minimum clearance between the end mill's cut and the vise jaw tops (D32,
# cad/config/shop-equipment/cnc.toml).
JAW_CLEAR_MIN_MM = 1.0
# A tap file's first motion: G53 G0 to machine Z0, the homed top (as the
# magnifying clamp's recipe: FluidNC sets an axis's machine position to its
# homing mpos_mm, default 0, and Z homes up); the owner (Pedro) confirmed
# it, answered in person 2026-11-21 (cnc rulings record): machine Z = 0 is
# the top of travel after homing.
MACHINE_Z_TOP_MM = 0.0
# Face passes start and finish with the cutter this far clear of the part's
# ends, so every plunge and stepover link is in the air beside it.
APPROACH_MM = 2.54
# The end mill's flat end (inside its corner chamfer) reaches at least this
# far past both faces the jaws grip (_cam_face.stations lays the passes out).
FACE_OVERHANG_MM = 0.5
# Plunges and drill R planes start this far above the stock top: real G0
# brings the tool down to it.
SAFE_MM = 1.0
# Moves between cuts run this far above the stock top.
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the gripped face; the
# parallels' length, every setup on the owner's two LittleMachineShop 1232
# sets (shop-equipment fixtures.parallels-lms-1232: 6 in long, four of each
# height).
JAW_DEPTH_MM = IN
PARALLEL_LENGTH_MM = 6 * IN
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# The pair bore's shop setting: the Haas chart's slotting record for the
# 1/2 in end mill (03-0060) in 1018, which its authored rpm and feed follow:
# the rough helix cuts the cutter's full width, and the finish and open
# turns, on the same feed, run under it (chart setting, NOT measured; #4076).
BORE_SETTING = "endmill-ferrous-1-2-var-4fl-1018-cf-haas-slot"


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
    """(rpm, mm/min) of the operation holding ``cut``: the shop setting it
    names (chip load × flutes × rpm), or, with no setting, the rpm and feed
    the cut itself authors."""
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


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


# How far the work stop's rod is taken to run out from the end it touches
# (a keep-out shape only; the owned stop's rod is 10 in).
STOP_REACH_MM = 4 * IN


def _stop_rod(
    p: dict[str, Any],
    end: float,
    side: int,
    y: tuple[float, float],
    base: float = 0.0,
) -> dict[str, Any]:
    """The work stop's rod as a keep-out (owner ruling 2026-11-24: "Yes, use
    the work stop for X0"): anywhere between the jaws (``y``), out from the
    blank's ``end`` on its ``side`` (-1 left, +1 right), from the parallels'
    top (``base``) up to the plan's highest rod top, and above that the
    clearance the plan promises (process.stop_clear_min_mm): a cutter that
    comes nearer the rod's top than that is a finding."""
    x = (end - STOP_REACH_MM, end) if side < 0 else (end, end + STOP_REACH_MM)
    top = base + p["stop_rod_top_max_mm"] + p["stop_clear_min_mm"]
    return _box("work stop rod", x, y, top)


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _grips(plan: dict[str, Any]) -> tuple[float, float, float, float]:
    """The jaw height less the parallels under the part (rule T-grip, the
    plan's Grip note), each agreed with the plan's restatement: upright
    (Setups 5-6), the skims (Setups 2-3), the height (Setup 4) and the
    lying setups (riser_height_mm: the outside faces, Setup 7, the holes,
    Setups 8-9, and the back's face-off, Setup 11). The vise rod lies on its
    outer parallel inside the skims' and the height's grip, and the work
    stop's rod, set in Setup 2 and left through Setup 4, still bears on the
    blank Setup 4's taller parallels lift."""
    p = plan["parameters"]
    grips = []
    for grip, parallels in (
        ("upright_grip_mm", "parallel_height_mm"),
        ("skim_grip_mm", "skim_parallel_height_mm"),
        ("height_grip_mm", "height_parallel_height_mm"),
        ("lying_grip_mm", "riser_height_mm"),
    ):
        value = p["vise_jaw_height_mm"] - p[parallels]
        _agree(plan, grip, value)
        grips.append(value)
    rod_dia = p["vise_rod_dia_mm"]
    for grip in grips[1:3]:
        if not 0 < rod_dia < grip:
            raise ValueError(
                f"vise rod Ø{rod_dia:.3f} does not sit inside the {grip:.3f} grip"
            )
    step = p["height_parallel_height_mm"] - p["skim_parallel_height_mm"]
    if not step < p["stop_rod_top_min_mm"] < p["stop_rod_top_max_mm"]:
        raise ValueError(
            f"the stop rod's top band {p['stop_rod_top_min_mm']:.3f}-"
            f"{p['stop_rod_top_max_mm']:.3f} over Setup 2's parallels does not "
            f"reach above Setup 4's, {step:.3f} higher"
        )
    return grips[0], grips[1], grips[2], grips[3]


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
    """Drill from ``top`` to ``tip`` in pecks of ``peck``, each with a full
    retract to the R plane and a rapid back to just above the last peck.
    Moves to and from the hole run at ``clear``."""
    if not (math.isfinite(peck) and peck > 0):
        raise ValueError(f"peck {peck!r} is not a positive step")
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
    """Zigzag faces at ``levels``: at each, one X pass per Y in ``ys``
    between the cutter-centre ends ``x``, alternating direction, starting at
    the low X end; every plunge, level change and stepover beside the part."""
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
            # Back to the low X side, beside the part, for the next level.
            lines.append(f"G1 X{x0:.3f} F{{feed}}")
        if z != levels[-1]:
            lines.append(f"G1 Y{ys[0]:.3f} F{{feed}}")
    return lines + [f"G0 Z{clear:.3f}"]


def _circle(cx: float, radius: float, z0: float, z1: float) -> list[str]:
    """One climb (G3) turn of ``radius`` about (``cx``, 0) from its +X point,
    descending from ``z0`` to ``z1`` (a flat circle when equal), in two
    half-turns so no arc's end is its start."""
    mid = _r((z0 + z1) / 2)
    left, right = _r(cx - radius), _r(cx + radius)
    return [
        f"G3 X{left:.3f} Y0.000 Z{mid:.3f} I{-_r(radius):.3f} J0.000 F{{feed}}",
        f"G3 X{right:.3f} Y0.000 Z{_r(z1):.3f} I{_r(radius):.3f} J0.000 F{{feed}}",
    ]


def _jaws_with_rod(
    z_top: float,
    x: tuple[float, float],
    across: float,
    jaw_w: float,
    rod_dia: float,
) -> list[dict[str, Any]]:
    """Vise jaws and the 1/8 in vise rod lying on a third parallel, as tall
    as the inner two, against the moving jaw: fixed jaw at Y = 0, vise rod
    at Y = [-across - rod_dia, -across] up to Z = rod_dia, moving jaw pushed
    out by rod_dia."""
    mid = (x[0] + x[1]) / 2
    span = (mid - jaw_w / 2, mid + jaw_w / 2)
    return [
        _box(
            "moving jaw",
            span,
            (-across - rod_dia - JAW_DEPTH_MM, -across - rod_dia),
            z_top,
        ),
        _box("vise rod", span, (-across - rod_dia, -across), rod_dia),
        _box("fixed jaw", span, (0.0, JAW_DEPTH_MM), z_top),
    ]


def _front_geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The half's sizes and ear holes from the export, each checked against
    the frame the recipe assumes: the mating face X0 with the bar face at +X,
    the bore axis along Y at the origin, the height along Y centred, the
    width along Z with the near side at +Z."""
    f = features["features"]
    near, far = f["near_side"]["plane"]["value"], f["far_side"]["plane"]["value"]
    width = near - far
    if not math.isclose(width, f["far_side"]["width_nominal"], abs_tol=1e-3):
        raise ValueError(
            f"near-to-far {width:.4f} is not the width {f['far_side']['width_nominal']}"
        )
    bottom, top = f["bottom_face"]["plane"]["value"], f["top_face"]["plane"]["value"]
    height = top - bottom
    if not math.isclose(height, f["top_face"]["height_nominal"], abs_tol=1e-3):
        raise ValueError(
            f"bottom-to-top {height:.4f} is not the height {f['top_face']['height_nominal']}"
        )
    if f["mating_face"]["plane"]["value"] != 0.0:
        raise ValueError("mating_face: expected at model X0")
    depth = f["bar_face"]["plane"]["value"]
    if not math.isclose(depth, f["bar_face"]["depth_nominal"], abs_tol=1e-3):
        raise ValueError(
            f"bar face at X {depth:.4f} is not the depth {f['bar_face']['depth_nominal']}"
        )
    bore = f["bore"]
    if bore["at"] != [0.0, 0.0, 0.0] or bore["axis"] != [0.0, 1.0, 0.0]:
        raise ValueError("bore: expected along Y through the model origin")
    bore_max = bore["mate_od_nominal"] + bore["diametral_clearance"][1]
    holes = []
    for name in ("ear_hole_1", "ear_hole_2"):
        hole = f[name]
        if hole["axis"] != [-1.0, 0.0, 0.0] or not math.isclose(
            hole["at"][0], depth, abs_tol=1e-3
        ):
            raise ValueError(
                f"{name}: expected through the part from the bar face along -X"
            )
        station = abs(hole["at"][2])
        if (
            not hole["station"][0]
            <= math.copysign(station, hole["at"][2])
            <= hole["station"][1]
        ):
            raise ValueError(
                f"{name}: Z {hole['at'][2]} is outside its station band {hole['station']}"
            )
        if not math.isclose(
            hole["at"][1] - bottom, hole["height_nominal"], abs_tol=1e-3
        ):
            raise ValueError(
                f"{name}: its height from the bottom is not {hole['height_nominal']}"
            )
        # The ear wall at the band extremes: the nearest station, the
        # largest hole and the largest bore (drawing note 1, MIN EAR WALL).
        wall = min(abs(s) for s in hole["station"]) - hole["dia"][1] / 2 - bore_max / 2
        if wall < hole["web_to_bore_min"] - 1e-6:
            raise ValueError(
                f"{name}: worst ear wall {wall:.4f} under the drawn {hole['web_to_bore_min']}"
            )
        holes.append(
            {
                "name": name,
                "at": hole["at"],
                "dia": hole["dia"],
                "nominal": hole["nominal_dia"],
            }
        )
    return {
        "width": width,
        "width_min": f["far_side"]["width"][0],
        "height": height,
        "height_band": f["top_face"]["height"],
        "depth": depth,
        "near": near,
        "bottom": bottom,
        "top": top,
        "holes": holes,
    }


def _front_context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _front_geometry(features)
    p = plan["parameters"]
    width, height, depth = g["width"], g["height"], g["depth"]

    # The blank: the square bar's section, sawn to length.
    section = p["blank_section_in"] * IN
    blank_min, blank_max = p["blank_length_min_in"] * IN, p["blank_length_max_in"] * IN
    end_skim, bottom_skim, mating_skim = (
        p["end_skim_mm"],
        p["bottom_skim_mm"],
        p["mating_skim_mm"],
    )
    upright_top = blank_max - end_skim
    _agree(plan, "upright_top_max_mm", upright_top)
    if blank_min - end_skim < width:
        raise ValueError(
            f"the shortest blank less the first-end skim, {blank_min - end_skim:.3f}, is under the width {width:.3f}"
        )
    bottom_level = section - bottom_skim
    mating_level = section - mating_skim
    _agree(plan, "bottom_level_mm", bottom_level)
    _agree(plan, "mating_level_mm", mating_level)
    if bottom_level <= height or mating_level <= depth:
        raise ValueError(
            "the section leaves nothing to face to the height or the depth"
        )
    # Setup 6: two blanks stacked front-to-back across Y on four 1/2 in parallels.
    pair_min = 2 * g["height_band"][0]
    pair_max = 2 * g["height_band"][1]
    _agree(plan, "width_pair_min_mm", pair_min)
    _agree(plan, "width_pair_max_mm", pair_max)
    vise_opening = shop["workholding"]["vise-pm-6"]["opening_mm"]
    if pair_max > vise_opening:
        raise ValueError(
            f"two blanks across Y ({pair_max:.3f}) exceed the vise opening ({vise_opening:.3f})"
        )
    if g["width_min"] - (p["vise_jaw_height_mm"] - p["parallel_height_mm"]) < JAW_CLEAR_MIN_MM:
        raise ValueError(
            "Setup 6 on the 1/2 in parallels clears the jaw tops by less than the 1.0 mm floor"
        )

    em = _shop_tool(plan, shop, "em-half")["diameter_mm"]
    d9 = _shop_tool(plan, shop, "drill-9")["diameter_mm"]
    r = em / 2
    for hole in g["holes"]:
        if not hole["dia"][0] <= d9 <= hole["dia"][1]:
            raise ValueError(f"#9 Ø{d9} is outside {hole['name']}'s band {hole['dia']}")
    step_max = p["face_stepover_max_mm"]
    import _cam_face

    corner = _cam_face.corner_mm(next(t["ref"] for t in plan["tools"] if t["id"] == "em-half"))
    face_cuts = (
        "bottom face",
        "mating face",
        "height",
        "first end",
        "length",
        "outside face",
    )
    face_rpm, face_feed = _setting(plan, shop, "bottom face")
    for name in face_cuts:
        if not math.isclose(_cut(plan, name, "cutter_dia_mm"), em, abs_tol=1e-6):
            raise ValueError(
                f"'{name}' cutter Ø{_cut(plan, name, 'cutter_dia_mm')}, the end mill is Ø{em}"
            )
        if _setting(plan, shop, name) != (face_rpm, face_feed):
            raise ValueError(f"'{name}' runs at another setting than 'bottom face'")
        if not math.isclose(_cut(plan, name, "radial_woc_mm"), step_max, abs_tol=1e-6):
            raise ValueError(
                f"'{name}' radial_woc_mm is not process.face_stepover_max_mm"
            )
    for name, doc in (
        ("bottom face", bottom_skim),
        ("mating face", mating_skim),
        ("first end", end_skim),
    ):
        if not math.isclose(_cut(plan, name, "axial_doc_mm"), doc, abs_tol=1e-6):
            raise ValueError(f"'{name}' axial_doc_mm is not its skim")
    level_max = p["face_step_max_mm"]
    height_levels = _levels(bottom_level, height, level_max)
    length_levels = _levels(upright_top, width, level_max)
    depth_levels = _levels(mating_level, depth, level_max)
    for name in ("height", "length", "outside face"):
        if not math.isclose(_cut(plan, name, "axial_doc_mm"), level_max, abs_tol=1e-6):
            raise ValueError(f"'{name}' axial_doc_mm is not process.face_step_max_mm")

    # Holes: spot under the drill (no chamfer at the mouth), then the #9
    # pecked with full retracts until its full diameter is past the mating
    # face, into the gap between the parallels.
    spot_rpm, spot_feed = _setting(plan, shop, "ear spot")
    drill_rpm, drill_feed = _setting(plan, shop, "ear drill")
    if not math.isclose(
        _cut(plan, "ear spot", "cutter_dia_mm"), p["spot_dia_mm"], abs_tol=1e-6
    ):
        raise ValueError("'ear spot' cutter_dia_mm is not process.spot_dia_mm")
    if p["spot_dia_mm"] >= d9:
        raise ValueError(
            "the spot is not under the #9 drill: it would chamfer the hole"
        )
    spot_depth = _spot_depth(p["spot_dia_mm"])
    peck = p["peck_mm"]
    op = _op_with_cut(plan, "ear drill")[0]
    if op["peck"] != {"step_mm": peck, "retract": "full"}:
        raise ValueError("'ear drill' peck is not process.peck_mm with full retract")
    if op["hole_depth_mm"] != "{{cad.depth_mm}}":
        raise ValueError("'ear drill' hole_depth_mm is not {{cad.depth_mm}}")
    tip = -(p["drill_past_mm"] + _point(d9))
    _agree(plan, "drill_tip_height_mm", tip)

    upright_grip, skim_grip, height_grip, lying_grip = _grips(plan)
    rod_dia = p["vise_rod_dia_mm"]
    jaw_w = p["vise_jaw_width_mm"]
    _agree(plan, "vise_lying_raw_inset_mm", -(jaw_w - blank_max) / 2)
    _agree(plan, "vise_lying_inset_mm", -(jaw_w - width) / 2)
    _agree(plan, "vise_upright_inset_mm", -(jaw_w - mating_level) / 2)
    # The setup pictures draw a face pass from the plan's restatement.
    _agree(plan, "face_overhang_mm", FACE_OVERHANG_MM)
    t = p["parallel_thickness_mm"]

    numbers = _tool_numbers(plan, FRONT_TOOLS)

    # Frames (model point p -> axes · (p - origin)). Raw faces: the mating
    # face's skim beyond X0, the bar face the rest of the section beyond it;
    # the bottom face's skim below it, the top face the rest above; raw_near
    # is the fixed sawn end (end_skim past near) that sits at X0 in Setups
    # 2-4, at Z = +end_skim in Setup 5 and (after skimming) at Z0 on the vise
    # bed in Setup 6.
    raw_mating = -mating_skim
    raw_outside = raw_mating + section
    raw_bottom = g["bottom"] - bottom_skim
    raw_top = raw_bottom + section
    raw_near = g["near"] + end_skim
    frames = {
        # Bottom up, raw outside against fixed jaw: raw_near at X0.
        "bottom": _frame([raw_outside, raw_top, raw_near], [1, 0, 0], [0, -1, 0]),
        # Mating up, machined B against fixed jaw (vise rod on raw top): raw_near at X0.
        "mating": _frame([raw_outside, g["bottom"], raw_near], [0, -1, 0], [-1, 0, 0]),
        # Top up, B down on parallels, machined M against fixed jaw (vise rod on raw outside).
        "top": _frame([0.0, g["bottom"], raw_near], [-1, 0, 0], [0, 1, 0]),
        # First end (near) up, machined Top against fixed jaw, machined M at X0 (LEFT).
        "first_end": _frame([0.0, g["top"], g["near"]], [0, 1, 0], [0, 0, 1]),
        # Other end (far) up, near down on vise bed, machined B against fixed jaw, M at X0.
        "length": _frame([0.0, g["bottom"], g["near"]], [0, -1, 0], [0, 0, -1]),
        # Bar face up, B against the fixed jaw, the far end at X0 against the
        # stop (LEFT) with the backs' (Setup 7): the near side N is the RIGHT end.
        "face": _frame([0.0, g["bottom"], g["near"] - width], [0, -1, 0], [1, 0, 0]),
        # As "face", X0 on the RIGHT end (N), the stop moved there (Setup 9).
        "outside": _frame([0.0, g["bottom"], g["near"]], [0, -1, 0], [1, 0, 0]),
    }
    raw_x = (0.0, blank_max)
    upright_x = (0.0, mating_level)
    stocks = {
        "bottom": (raw_x, (-section, 0.0), (0.0, section)),
        "mating": (raw_x, (-bottom_level, 0.0), (0.0, section)),
        "top": (raw_x, (-mating_level, 0.0), (0.0, bottom_level)),
        "first_end": (upright_x, (-height, 0.0), (-upright_top, end_skim)),
        "length": (upright_x, (-pair_max, 0.0), (0.0, upright_top)),
        "face": ((0.0, width), (-height, 0.0), (0.0, mating_level)),
        "outside": ((-width, 0.0), (-height, 0.0), (0.0, mating_level)),
    }
    for key in ("bottom", "mating", "top"):
        x0 = _to(frames[key], [0.0, 0.0, raw_near])[0]
        if not math.isclose(x0, 0.0, abs_tol=1e-6):
            raise ValueError(f"{key}: the left sawn end is not at X0")
    for key in ("first_end", "length"):
        x0 = _to(frames[key], [0.0, 0.0, g["near"]])[0]
        if not math.isclose(x0, 0.0, abs_tol=1e-6):
            raise ValueError(f"{key}: the mating face M is not at X0")
    for key, x_span in (("face", (0.0, width)), ("outside", (-width, 0.0))):
        ends = sorted(_to(frames[key], [0.0, 0.0, z])[0] for z in (g["near"] - width, g["near"]))
        if not all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(ends, x_span)):
            raise ValueError(f"{key}: the part is not at X {x_span}")
    holes = []
    for hole in g["holes"]:
        x, y, _z = _to(frames["outside"], hole["at"])
        holes.append([_r(x), _r(y)])
    if not all(-width < x < 0 and -height < y < 0 for x, y in holes):
        raise ValueError(
            f"ear holes {holes} are not on the part in the sh-column-clamp-front-11-spot frame"
        )
    # The holes clear the parallels: each falls between them.
    for x, y in holes:
        if not (-height + t < y - d9 / 2 and y + d9 / 2 < -t):
            raise ValueError(f"the ear hole at Y {y} reaches a parallel ({t} thick)")

    # The end mill's flutes from the face setting it runs at.
    face_setting = shop["settings"][_op_with_cut(plan, "bottom face")[0]["settings"]]
    em_tool = {
        "tool": "em-half",
        "dia": em,
        "shape": "endmill",
        "flutes": face_setting["flutes"],
        "rpm": face_rpm,
        "feed": face_feed,
        "plunge": face_feed,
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
    drill_tool = {
        "tool": "drill-9",
        "dia": d9,
        "shape": "drill",
        "tip_angle": DRILL_POINT_DEG,
        "rpm": drill_rpm,
        "feed": drill_feed,
        "plunge": drill_feed,
    }

    def run(x: tuple[float, float]) -> tuple[float, float]:
        return (x[0] - r - APPROACH_MM, x[1] + r + APPROACH_MM)

    square_ys = _cam_face.stations((-section, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    mating_ys = _cam_face.stations((-bottom_level, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    top_ys = _cam_face.stations((-mating_level, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    split_ys = _cam_face.stations((-height, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    pair_ys = _cam_face.stations((-pair_max, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    faces = {
        "bottom_face": (
            [bottom_level],
            section,
            run(raw_x),
            square_ys,
            (-section, 0.0),
            blank_max,
        ),
        "mating_face": (
            [mating_level],
            section,
            run(raw_x),
            mating_ys,
            (-bottom_level, 0.0),
            blank_max,
        ),
        "top_face": (
            height_levels,
            bottom_level,
            run(raw_x),
            top_ys,
            (-mating_level, 0.0),
            blank_max,
        ),
        "first_end": (
            [0.0],
            end_skim,
            run(upright_x),
            split_ys,
            (-height, 0.0),
            mating_level,
        ),
        "length": (
            length_levels,
            upright_top,
            run(upright_x),
            pair_ys,
            (-pair_max, 0.0),
            mating_level,
        ),
        "outside_face": (
            depth_levels,
            mating_level,
            run((0.0, width)),
            split_ys,
            (-height, 0.0),
            width,
        ),
    }
    frame_of = {
        "bottom_face": "bottom",
        "mating_face": "mating",
        "top_face": "top",
        "first_end": "first_end",
        "length": "length",
        "outside_face": "face",
    }
    jobs = []
    for key, (levels, top, xs, ys, _y, _span) in faces.items():
        jobs.append(
            {
                **em_tool,
                "frame": frame_of[key],
                "label": key.replace("_", " "),
                "stock": stocks[frame_of[key]],
                "ops": [
                    [
                        key,
                        f"face the {key.replace('_', ' ')}",
                        _face(levels, top, xs, ys),
                    ]
                ],
            }
        )
    clear = depth + CLEAR_MM
    jobs.append(
        {
            **spot_tool,
            "frame": "outside",
            "label": "ear spot",
            "stock": stocks["outside"],
            "ops": [
                [
                    "ear_spot",
                    "spot both ear holes",
                    [
                        line
                        for xy in holes
                        for line in _spot(xy, depth, depth - spot_depth, clear)
                    ],
                ]
            ],
        }
    )
    jobs.append(
        {
            **drill_tool,
            "frame": "outside",
            "label": "ear drill",
            "stock": stocks["outside"],
            "ops": [
                [
                    "ear_drill",
                    "drill both ear holes #9",
                    [
                        line
                        for xy in holes
                        for line in _pecked(xy, depth, tip, peck, clear)
                    ],
                ]
            ],
        }
    )

    def jaws(
        z_top: float, x: tuple[float, float], y: tuple[float, float]
    ) -> list[dict[str, Any]]:
        mid = (x[0] + x[1]) / 2
        span = (mid - jaw_w / 2, mid + jaw_w / 2)
        return [
            _box("moving jaw", span, (y[0] - JAW_DEPTH_MM, y[0]), z_top),
            _box("fixed jaw", span, (y[1], y[1] + JAW_DEPTH_MM), z_top),
        ]

    def parallels(
        x: tuple[float, float], y: tuple[float, float]
    ) -> list[dict[str, Any]]:
        mid = (x[0] + x[1]) / 2
        span = (mid - PARALLEL_LENGTH_MM / 2, mid + PARALLEL_LENGTH_MM / 2)
        return [
            _box("moving-jaw parallels", span, (y[0], y[0] + t), 0.0),
            _box("fixed-jaw parallels", span, (y[1] - t, y[1]), 0.0),
        ]

    upright_base = -(blank_min - end_skim)
    length_mid = mating_level / 2
    length_jaw_span = (length_mid - jaw_w / 2, length_mid + jaw_w / 2)
    keep = {
        "bottom_face": jaws(skim_grip, raw_x, (-section, 0.0)),
        "mating_face": _jaws_with_rod(skim_grip, raw_x, bottom_level, jaw_w, rod_dia),
        "top_face": _jaws_with_rod(height_grip, raw_x, mating_level, jaw_w, rod_dia),
        "first_end": jaws(upright_grip + upright_base, upright_x, (-height, 0.0)),
        # Setup 6: two blanks on four 1/2 in parallels; moving jaw covers full
        # min-to-max two-blank stack band.
        "length": [
            _box(
                "moving jaw",
                length_jaw_span,
                (-pair_max - JAW_DEPTH_MM, -pair_min),
                upright_grip,
            ),
            _box(
                "fixed jaw",
                length_jaw_span,
                (0.0, JAW_DEPTH_MM),
                upright_grip,
            ),
        ],
        "outside_face": jaws(lying_grip, (0.0, width), (-height, 0.0)),
    }
    # Work stop rod: left end in Setups 2-7, right end (N) in Setup 9.
    keep["bottom_face"].append(_stop_rod(p, 0.0, -1, (-section, 0.0)))
    keep["mating_face"].append(_stop_rod(p, 0.0, -1, (-bottom_level, 0.0)))
    keep["top_face"].append(_stop_rod(p, 0.0, -1, (-mating_level, 0.0)))
    keep["first_end"].append(_stop_rod(p, 0.0, -1, (-height, 0.0), upright_base))
    keep["length"].append(_stop_rod(p, 0.0, -1, (-pair_max, 0.0)))
    keep["outside_face"].append(_stop_rod(p, 0.0, -1, (-height, 0.0)))
    drill_keep = (
        jaws(lying_grip, (-width, 0.0), (-height, 0.0))
        + [_stop_rod(p, 0.0, 1, (-height, 0.0))]
        + parallels((-width, 0.0), (-height, 0.0))
    )

    tn = numbers
    expect: list[list[Any]] = []

    def face_checks(key: str) -> list[list[Any]]:
        levels, top, _xs, _ys, y, span = faces[key]
        return [
            ["depth", {"z_min": _r(levels[-1])}],
            ["rapids_clear", {"z_top": top}],
            ["air_feed", {"z_top": top}],
            *[
                [
                    "face_passes",
                    {
                        "z": _r(z),
                        "y": list(y),
                        "max_engagement": step_max,
                        "radius": r,
                        "span": span,
                        "corner": corner,
                        "overhang": FACE_OVERHANG_MM,
                    },
                ]
                for z in levels
            ],
            ["keep_out", {"radius": r, "boxes": keep[key]}],
        ]

    def hole_checks(bottom: float, radius: float) -> list[list[Any]]:
        return [
            ["holes", {"centres": holes, "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": depth, "open_holes": holes}],
            ["vertical_below_top", {"z_top": depth}],
            ["air_feed", {"z_top": depth}],
            ["keep_out", {"radius": radius, "boxes": drill_keep}],
        ]

    single = {
        "sh-column-clamp-01-bottom": "bottom_face",
        "sh-column-clamp-02-mating": "mating_face",
        "sh-column-clamp-03-height": "top_face",
        "sh-column-clamp-04-first-end": "first_end",
        "sh-column-clamp-05-length": "length",
        "sh-column-clamp-06-face": "outside_face",
    }
    for name, key in single.items():
        top = faces[key][1]
        expect += [
            [
                name,
                "tool_changes",
                {"z_top": top, "tools": [tn["em-half"]], "loads_first": True},
            ],
            [name, "spindle", {"rpm": [[face_rpm]]}],
            [name, "pauses", {"z_top": top, "count": 0}],
            *[[name, check, kwargs] for check, kwargs in face_checks(key)],
        ]
    for name, tool, rpm, bottom, radius in (
        ("sh-column-clamp-front-11-spot", "spot", spot_rpm, depth - spot_depth, CENTRE_DRILL["body_mm"] / 2),
        ("sh-column-clamp-front-12-drill", "drill-9", drill_rpm, tip, d9 / 2),
    ):
        expect += [
            [name, "tool_changes", {"z_top": depth, "tools": [tn[tool]], "loads_first": True}],
            [name, "spindle", {"rpm": [[rpm]]}],
            [name, "pauses", {"z_top": depth, "count": 0}],
            [name, "depth", {"z_min": _r(bottom)}],
            *[[name, check, kwargs] for check, kwargs in hole_checks(bottom, radius)],
        ]

    return {
        "step": step_path,
        "frames": frames,
        "jobs": jobs,
        "manual": {},
        "expect": expect,
    }


def _back_geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The half's sizes and tapped ear holes from the export, each checked
    against the frame the recipe assumes: the bore axis along Y at the model
    origin, the split line (the mating face before its final facing) at X0
    with the back face at −X and the faced mating face the grip offset
    behind it, the height along Y centred, the width along Z with the near
    side at +Z."""
    f = features["features"]
    near, far = f["near_side"]["plane"]["value"], f["far_side"]["plane"]["value"]
    width = near - far
    if not math.isclose(width, f["far_side"]["width_nominal"], abs_tol=1e-3):
        raise ValueError(
            f"near-to-far {width:.4f} is not the width {f['far_side']['width_nominal']}"
        )
    bottom, top = f["bottom_face"]["plane"]["value"], f["top_face"]["plane"]["value"]
    height = top - bottom
    if not math.isclose(height, f["top_face"]["height_nominal"], abs_tol=1e-3):
        raise ValueError(
            f"bottom-to-top {height:.4f} is not the height {f['top_face']['height_nominal']}"
        )
    mating, back = f["mating_face"], f["back_face"]
    grip = mating["grip_offset_nominal"]
    if not math.isclose(-mating["plane"]["value"], grip, abs_tol=1e-3):
        raise ValueError(
            f"mating face at X {mating['plane']['value']} is not the grip offset {grip} behind the bore axis"
        )
    pre_depth = -back["plane"]["value"]
    if not math.isclose(pre_depth, back["depth_nominal"] + grip, abs_tol=1e-3):
        raise ValueError(
            f"back face at X {back['plane']['value']} is not the depth plus the grip offset"
        )
    bore = f["bore"]
    if bore["at"] != [0.0, 0.0, 0.0] or bore["axis"] != [0.0, 1.0, 0.0]:
        raise ValueError("bore: expected along Y through the model origin")
    bore_band = [bore["mate_od_nominal"] + c for c in bore["diametral_clearance"]]
    if not bore_band[0] <= bore["dia_ref"] <= bore_band[1]:
        raise ValueError(f"bore Ø{bore['dia_ref']} is outside its band {bore_band}")
    holes = []
    for name in ("ear_tap_1", "ear_tap_2"):
        hole = f[name]
        if hole["axis"] != [1.0, 0.0, 0.0] or not math.isclose(
            hole["at"][0], -pre_depth, abs_tol=1e-3
        ):
            raise ValueError(
                f"{name}: expected through the part from the back face along +X"
            )
        if not hole["station"][0] <= hole["at"][2] <= hole["station"][1]:
            raise ValueError(
                f"{name}: Z {hole['at'][2]} is outside its station band {hole['station']}"
            )
        if not math.isclose(
            hole["at"][1] - bottom, hole["height_nominal"], abs_tol=1e-3
        ):
            raise ValueError(
                f"{name}: its height from the bottom is not {hole['height_nominal']}"
            )
        holes.append(
            {
                "name": name,
                "at": hole["at"],
                "dia": hole["dia"],
                "station": abs(hole["at"][2]),
            }
        )
    return {
        "width": width,
        "width_min": f["far_side"]["width"][0],
        "height": height,
        "height_band": f["top_face"]["height"],
        "height_max": f["top_face"]["height"][1],
        "pre_depth": pre_depth,
        "grip": grip,
        "near": near,
        "bottom": bottom,
        "top": top,
        "bore_dia": bore["dia_ref"],
        "bore_band": bore_band,
        "holes": holes,
    }


def _back_context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _back_geometry(features)
    p = plan["parameters"]
    width, height, pre_depth = g["width"], g["height"], g["pre_depth"]

    # The blank: the square bar's section, sawn to length.
    section = p["blank_section_in"] * IN
    _agree(plan, "blank_section_mm", section)
    blank_min, blank_max = p["blank_length_min_in"] * IN, p["blank_length_max_in"] * IN
    end_skim, bottom_skim, mating_skim = (
        p["end_skim_mm"],
        p["bottom_skim_mm"],
        p["mating_skim_mm"],
    )
    upright_top = blank_max - end_skim
    _agree(plan, "upright_top_max_mm", upright_top)
    if blank_min - end_skim < width:
        raise ValueError(
            f"the shortest blank less the first-end skim, {blank_min - end_skim:.3f}, is under the width {width:.3f}"
        )
    bottom_level = section - bottom_skim
    mating_level = section - mating_skim
    _agree(plan, "bottom_level_mm", bottom_level)
    _agree(plan, "mating_level_mm", mating_level)
    if bottom_level <= height or mating_level <= pre_depth:
        raise ValueError(
            "the section leaves nothing to face to the height or the depth"
        )
    # Setup 6: two blanks stacked front-to-back across Y on four 1/2 in parallels.
    pair_min = 2 * g["height_band"][0]
    pair_max = 2 * g["height_band"][1]
    _agree(plan, "width_pair_min_mm", pair_min)
    _agree(plan, "width_pair_max_mm", pair_max)
    vise_opening = shop["workholding"]["vise-pm-6"]["opening_mm"]
    if pair_max > vise_opening:
        raise ValueError(
            f"two blanks across Y ({pair_max:.3f}) exceed the vise opening ({vise_opening:.3f})"
        )
    if g["width_min"] - (p["vise_jaw_height_mm"] - p["parallel_height_mm"]) < JAW_CLEAR_MIN_MM:
        raise ValueError(
            "Setup 6 on the 1/2 in parallels clears the jaw tops by less than the 1.0 mm floor"
        )

    em_record = _shop_tool(plan, shop, "em-half")
    em = em_record["diameter_mm"]
    d29 = _shop_tool(plan, shop, "drill-29")["diameter_mm"]
    tap = _shop_tool(plan, shop, "tap-8-32")
    r = em / 2
    if not math.isclose(d29, tap["tap_drill_mm"], abs_tol=1e-6):
        raise ValueError(
            f"#29 Ø{d29} is not the 8-32 tap's drill {tap['tap_drill_mm']}"
        )
    for hole in g["holes"]:
        if not hole["dia"][0] <= d29 <= hole["dia"][1]:
            raise ValueError(
                f"#29 Ø{d29} is outside {hole['name']}'s band {hole['dia']}"
            )
    step_max = p["face_stepover_max_mm"]
    import _cam_face

    corner = _cam_face.corner_mm(next(t["ref"] for t in plan["tools"] if t["id"] == "em-half"))
    face_cuts = (
        "bottom face",
        "mating face",
        "height",
        "first end",
        "length",
        "outside face",
        "face off",
    )
    face_rpm, face_feed = _setting(plan, shop, "bottom face")
    for name in face_cuts:
        if not math.isclose(_cut(plan, name, "cutter_dia_mm"), em, abs_tol=1e-6):
            raise ValueError(
                f"'{name}' cutter Ø{_cut(plan, name, 'cutter_dia_mm')}, the end mill is Ø{em}"
            )
        if _setting(plan, shop, name) != (face_rpm, face_feed):
            raise ValueError(f"'{name}' runs at another setting than 'bottom face'")
        if not math.isclose(_cut(plan, name, "radial_woc_mm"), step_max, abs_tol=1e-6):
            raise ValueError(
                f"'{name}' radial_woc_mm is not process.face_stepover_max_mm"
            )
    for name, doc in (
        ("bottom face", bottom_skim),
        ("mating face", mating_skim),
        ("first end", end_skim),
    ):
        if not math.isclose(_cut(plan, name, "axial_doc_mm"), doc, abs_tol=1e-6):
            raise ValueError(f"'{name}' axial_doc_mm is not its skim")
    # The face-off's depth: the plan restates the export's grip offset as a
    # process parameter (the measured envelope reads plan numbers only).
    if not math.isclose(p["grip_offset_mm"], g["grip"], abs_tol=1e-6):
        raise ValueError(
            f"process.grip_offset_mm {p['grip_offset_mm']:g} is not the export's grip offset {g['grip']:g}"
        )
    if not math.isclose(
        _cut(plan, "face off", "axial_doc_mm"), g["grip"], abs_tol=1e-6
    ):
        raise ValueError("'face off' axial_doc_mm is not process.grip_offset_mm")
    level_max = p["face_step_max_mm"]
    height_levels = _levels(bottom_level, height, level_max)
    length_levels = _levels(upright_top, width, level_max)
    depth_levels = _levels(mating_level, pre_depth, level_max)
    for name in ("height", "length", "outside face"):
        if not math.isclose(_cut(plan, name, "axial_doc_mm"), level_max, abs_tol=1e-6):
            raise ValueError(f"'{name}' axial_doc_mm is not process.face_step_max_mm")

    # Holes: spot under the drill, then the #29 pecked with full retracts
    # until its full diameter is past the mating face, into the gap between
    # the parallels.
    spot_rpm, spot_feed = _setting(plan, shop, "ear spot")
    drill_rpm, drill_feed = _setting(plan, shop, "ear drill")
    if not math.isclose(
        _cut(plan, "ear spot", "cutter_dia_mm"), p["spot_dia_mm"], abs_tol=1e-6
    ):
        raise ValueError("'ear spot' cutter_dia_mm is not process.spot_dia_mm")
    if p["spot_dia_mm"] >= d29:
        raise ValueError(
            "the spot is not under the #29 drill: it would chamfer the hole"
        )
    spot_depth = _spot_depth(p["spot_dia_mm"])
    peck = p["peck_mm"]
    op = _op_with_cut(plan, "ear drill")[0]
    if op["peck"] != {"step_mm": peck, "retract": "full"}:
        raise ValueError("'ear drill' peck is not process.peck_mm with full retract")
    if op["hole_depth_mm"] != "{{cad.pre_face_depth_mm}}":
        raise ValueError("'ear drill' hole_depth_mm is not {{cad.pre_face_depth_mm}}")
    tip = -(p["drill_past_mm"] + _point(d29))
    _agree(plan, "drill_tip_height_mm", tip)

    upright_grip, skim_grip, height_grip, lying_grip = _grips(plan)
    rod_dia = p["vise_rod_dia_mm"]
    jaw_w = p["vise_jaw_width_mm"]
    _agree(plan, "vise_lying_raw_inset_mm", -(jaw_w - blank_max) / 2)
    _agree(plan, "vise_lying_inset_mm", -(jaw_w - width) / 2)
    _agree(plan, "vise_upright_inset_mm", -(jaw_w - mating_level) / 2)
    # The setup pictures draw a face pass from the plan's restatement.
    _agree(plan, "face_overhang_mm", FACE_OVERHANG_MM)
    t = p["parallel_thickness_mm"]
    # The tap stack's ceiling (the tap guide's reach out of its collet plus
    # the tap's in its wrench): spindle-to-table maximum less the tool-change
    # clearance, the vise bed, the parallels, the setup's tallest stock (the
    # mating-face thickness, as the capacity check takes it) and the collet's
    # gauge, rounded down to .01 in.
    machine = shop["machines"]["pm-30mv"]
    tap_stack = (
        machine["spindle_to_table_mm"][1]
        - shop["limits"]["tool_change_clearance_mm"]
        - p["vise_bed_height_mm"]
        - p["riser_height_mm"]
        - mating_level
        - p["r8_collet_gauge_mm"]
    )
    tap_stack_max = math.floor(tap_stack / 0.254 + 1e-9) * 0.254
    _agree(plan, "tap_stack_max_mm", tap_stack_max)
    # The tap's own reach in its wrench: the stack less the guide's length,
    # rounded down to .01 in.
    _agree(
        plan,
        "tap_wrench_reach_max_mm",
        math.floor((tap_stack_max - TAP_GUIDE_OAL_MM) / 0.254 + 1e-9) * 0.254,
    )

    names = {tool["id"]: tool["name"] for tool in plan["tools"]}
    numbers = _tool_numbers(plan, BACK_TOOLS)

    # Frames (model point p -> axes · (p - origin)). The split line (the
    # mating face before its facing) is model X0 and the back face −X. Raw
    # faces: the mating face's skim beyond X0, the back face the rest of the
    # section beyond it; the bottom face's skim below it, the top the rest;
    # raw_far is the fixed sawn end (end_skim past far) that sits at X0 in
    # Setups 2-4, at Z = +end_skim in Setup 5 and (after skimming) at Z0 on
    # the vise bed in Setup 6.
    raw_mating = mating_skim
    raw_outside = raw_mating - section
    raw_bottom = g["bottom"] - bottom_skim
    raw_top = raw_bottom + section
    near = g["near"]
    far = near - width
    raw_far = far - end_skim
    frames = {
        # Bottom up, raw outside against fixed jaw: raw_far at X0.
        "bottom": _frame([raw_outside, raw_top, raw_far], [-1, 0, 0], [0, -1, 0]),
        # Mating up, machined B against fixed jaw (vise rod on raw top): raw_far at X0.
        "mating": _frame([raw_outside, g["bottom"], raw_far], [0, -1, 0], [1, 0, 0]),
        # Top up, B down on parallels, machined M against fixed jaw (vise rod on raw outside).
        "top": _frame([0.0, g["bottom"], raw_far], [1, 0, 0], [0, 1, 0]),
        # First end (far) up, machined Top against fixed jaw, machined M at X0 (LEFT).
        "first_end": _frame([0.0, g["top"], far], [0, 1, 0], [0, 0, -1]),
        # Other end (near) up, far down on vise bed, machined B against fixed jaw, M at X0.
        "length": _frame([0.0, g["bottom"], far], [0, -1, 0], [0, 0, 1]),
        # Outside face up, B against the fixed jaw: the near side N is the LEFT end.
        "outside": _frame([0.0, g["bottom"], near], [0, -1, 0], [-1, 0, 0]),
        # The bolted pair: the back toward the fixed jaw, the N ends at X0.
        "pair": _frame([0.0, g["bottom"], near], [-1, 0, 0], [0, 1, 0]),
        # The back alone, mating face up, B against fixed jaw: far end at X0 (LEFT,
        # against the work stop moved back there from Setup 9), N at +width, Z0 mating face.
        "face_off": _frame([0.0, g["bottom"], far], [0, -1, 0], [1, 0, 0]),
    }

    def x_range(key: str) -> tuple[float, float]:
        ends = sorted(_to(frames[key], [0.0, 0.0, z])[0] for z in (near, far))
        if not math.isclose(min(abs(e) for e in ends), 0.0, abs_tol=1e-6):
            raise ValueError(f"{key}: no end of the part is at X0")
        return (ends[0], ends[1])

    for key in ("bottom", "mating", "top"):
        x0 = _to(frames[key], [0.0, 0.0, raw_far])[0]
        if not math.isclose(x0, 0.0, abs_tol=1e-6):
            raise ValueError(f"{key}: the left sawn end is not at X0")
    for key in ("first_end", "length"):
        x0 = _to(frames[key], [0.0, 0.0, far])[0]
        if not math.isclose(x0, 0.0, abs_tol=1e-6):
            raise ValueError(f"{key}: the mating face M is not at X0")

    xr = {key: x_range(key) for key in ("outside", "pair", "face_off")}
    if xr["outside"] != (0.0, width) or xr["pair"] != (0.0, width):
        raise ValueError(
            "sh-column-clamp-back-07-spot to -10-tap-2 and the pair: N is not the left end"
        )
    if xr["face_off"] != (0.0, width):
        raise ValueError("sh-column-clamp-back-15-face-off: far end is not the left end")
    # The front's depth (its band, as the pair is assembled from any front)
    # and this back's pre-face depth band (the depth band plus the grip
    # offset nominal, as the plan sizes it): the stock takes the nominals,
    # the keep-outs and the screw check the band ends that bring each
    # obstacle nearest.
    front_min, front_max = p["other_half_depth_min_mm"], p["other_half_depth_max_mm"]
    front_depth = (front_min + front_max) / 2
    pre_min, pre_max = (
        d + g["grip"] for d in features["features"]["back_face"]["depth"]
    )
    height_max = g["height_max"]
    raw_x = (0.0, blank_max)
    upright_x = (0.0, mating_level)
    stocks = {
        "bottom": (raw_x, (-section, 0.0), (0.0, section)),
        "mating": (raw_x, (-bottom_level, 0.0), (0.0, section)),
        "top": (raw_x, (-mating_level, 0.0), (0.0, bottom_level)),
        "first_end": (upright_x, (-height, 0.0), (-upright_top, end_skim)),
        "length": (upright_x, (-pair_max, 0.0), (0.0, upright_top)),
        "outside": (xr["outside"], (-height, 0.0), (0.0, mating_level)),
        "pair": (xr["pair"], (-front_depth, pre_depth), (0.0, height_max)),
        "face_off": (xr["face_off"], (-height, 0.0), (-pre_depth, 0.0)),
    }
    holes = []
    for hole in g["holes"]:
        x, y, _z = _to(frames["outside"], hole["at"])
        holes.append([_r(x), _r(y)])
    if not all(0 < x < width and -height < y < 0 for x, y in holes):
        raise ValueError(
            f"ear holes {holes} are not on the part in the sh-column-clamp-back-07-spot frame"
        )
    for _x, y in holes:
        if not (-height + t < y - d29 / 2 and y + d29 / 2 < -t):
            raise ValueError(f"the ear hole at Y {y} reaches a parallel ({t} thick)")

    # The pair bore: centred on the split line at the bore's station from N.
    bore_x, bore_y, _ = _to(frames["pair"], [0.0, 0.0, 0.0])
    if not math.isclose(bore_y, 0.0, abs_tol=1e-9):
        raise ValueError("the bore is not on the split line")
    bore_x = _r(bore_x)
    big = g["bore_dia"] / 2
    r_finish = big - r
    r_rough = r_finish - p["bore_finish_stock_mm"]
    if not 0 < r_rough < r:
        raise ValueError(
            f"the rough helix's radius {r_rough:.3f} leaves a core or exceeds the cutter's {r:.3f}"
        )
    r_open = r_finish + p["bore_open_mm"] / 2
    if 2 * (r_open + r) > g["bore_band"][1] or 2 * (r_finish + r) < g["bore_band"][0]:
        raise ValueError("the finish or the opened bore is outside the bore band")
    bore_top = height_max
    bore_bottom = -p["bore_past_mm"]
    if em_record["flute_length_mm"] < bore_top - bore_bottom:
        raise ValueError(
            "the end mill's flutes do not cover the pair's height and the run past"
        )
    turns = math.ceil((bore_top - bore_bottom) / p["helix_pitch_mm"] - 1e-9)
    pitch = (bore_top - bore_bottom) / turns
    if not math.isclose(
        _cut(plan, "bore rough", "axial_doc_mm"), p["helix_pitch_mm"], abs_tol=1e-6
    ):
        raise ValueError("'bore rough' axial_doc_mm is not process.helix_pitch_mm")
    # The bore's feeds: the slot setting's chip load holds at the cutter's
    # edge, which runs (r_rough + r)/r_rough faster than its centre on the
    # helix (BORE_SETTING).
    chart = shop["settings"][BORE_SETTING]
    bore_rpm = float(chart["rpm"])
    chart_feed = chart["chip_load_mm_per_tooth"] * chart["flutes"] * bore_rpm
    bore_feed = chart_feed * r_rough / (r_rough + r)
    _agree(plan, "bore_feed_per_min_mm", bore_feed)
    for name in ("bore rough", "bore finish", "bore open"):
        if _setting(plan, shop, name) != (bore_rpm, p["bore_feed_per_min_mm"]):
            raise ValueError(
                f"'{name}' does not run at {bore_rpm:g} rpm and process.bore_feed_per_min_mm"
            )
    # The pair's holding: a parallel under each outside face's band behind
    # the bore, the back's stopped short of it along the jaws; a 1-2-3 block
    # between the moving jaw and the front's bar face, between the screw
    # heads. Both outside faces stand .685 from the axis (owner ruling
    # 2026-12-18), so the front's check covers the back's band too; the back
    # parallel's stop is a keep-out of the bore programs (``back parallel``).
    if front_min - t <= big:
        raise ValueError("the front's parallel reaches under the bore")
    head = p["screw_head_dia_mm"] / 2
    station = min(h["station"] for h in g["holes"])
    if p["spacer_block_width_mm"] / 2 >= station - head:
        raise ValueError("the 1-2-3 block reaches the screw heads")
    # The least pair Setup 10 accepts: the thinnest front and a SHORT back at
    # the window's floor, the screw at its longest (its nominal: ASME
    # B18.6.3 holds the length to −.06/+0). Its tip must stand under the
    # back face by the bench check's printed minimum (#4336).
    screw_tip = (
        front_min + min(pre_min, p["pre_face_short_min_mm"]) - p["screw_length_mm"]
    )
    if screw_tip <= 0:
        raise ValueError(
            "the screws stand out of the back face against the fixed jaw in the least pair"
        )
    _agree(plan, "screw_tip_least_pair_mm", screw_tip)
    # A depth-rod reading seats twice, the beam on the back face and the rod
    # on the recessed tip: each carries the calipers' repeatability.
    if p["screw_tip_below_min_mm"] < 2 * CALIPER_REPEATABILITY_MM - 1e-9:
        raise ValueError(
            "process.screw_tip_below_min_mm is under the depth reading's two "
            "seats' caliper repeatability"
        )
    if screw_tip < p["screw_tip_below_min_mm"]:
        raise ValueError(
            f"the least pair's screw tip, {screw_tip:.3f} under the back face, is under "
            "process.screw_tip_below_min_mm"
        )
    _agree(
        plan, "pair_jaw_span_mm", front_depth + pre_depth + p["spacer_block_length_mm"]
    )
    # The Weldon holder's face stays above the 1-2-3 block and the fixed jaw
    # (its Ø34.90 nose overhangs both from the bore's edge) with the cutter
    # at the bottom of the bore: the holder's fixed projection sets it.
    _agree(plan, "bore_tip_height_mm", bore_bottom)
    holder_face = bore_bottom + p["bore_mill_projection_min_mm"]
    for what, z in (
        ("the 1-2-3 block", p["spacer_block_height_mm"] - p["pair_parallel_height_mm"]),
        ("the fixed jaw", p["vise_jaw_height_mm"] - p["pair_parallel_height_mm"]),
    ):
        if holder_face <= z:
            raise ValueError(
                f"at the bore's bottom the holder's face, Z {holder_face:.2f}, is not above {what}, Z {z:.2f}"
            )

    em_tool = {
        "tool": "em-half",
        "dia": em,
        "shape": "endmill",
        "flutes": shop["settings"][_op_with_cut(plan, "bottom face")[0]["settings"]][
            "flutes"
        ],
        "rpm": face_rpm,
        "feed": face_feed,
        "plunge": face_feed,
    }
    bore_tool = {**em_tool, "rpm": bore_rpm, "feed": bore_feed, "plunge": bore_feed}
    spot_tool = {
        "tool": "spot",
        "dia": CENTRE_DRILL["body_mm"],
        "shape": "drill",
        "tip_angle": CENTRE_DRILL["point_deg"],
        "rpm": spot_rpm,
        "feed": spot_feed,
        "plunge": spot_feed,
    }
    drill_tool = {
        "tool": "drill-29",
        "dia": d29,
        "shape": "drill",
        "tip_angle": DRILL_POINT_DEG,
        "rpm": drill_rpm,
        "feed": drill_feed,
        "plunge": drill_feed,
    }

    def run(x: tuple[float, float]) -> tuple[float, float]:
        return (x[0] - r - APPROACH_MM, x[1] + r + APPROACH_MM)

    square_ys = _cam_face.stations((-section, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    mating_ys = _cam_face.stations((-bottom_level, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    top_ys = _cam_face.stations((-mating_level, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    split_ys = _cam_face.stations((-height, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    pair_ys = _cam_face.stations((-pair_max, 0.0), r, corner, step_max, FACE_OVERHANG_MM)
    grip = g["grip"]
    faces = {
        "bottom_face": (
            [bottom_level],
            section,
            run(raw_x),
            square_ys,
            (-section, 0.0),
            blank_max,
            "bottom",
        ),
        "mating_face": (
            [mating_level],
            section,
            run(raw_x),
            mating_ys,
            (-bottom_level, 0.0),
            blank_max,
            "mating",
        ),
        "top_face": (
            height_levels,
            bottom_level,
            run(raw_x),
            top_ys,
            (-mating_level, 0.0),
            blank_max,
            "top",
        ),
        "first_end": (
            [0.0],
            end_skim,
            run(upright_x),
            split_ys,
            (-height, 0.0),
            mating_level,
            "first_end",
        ),
        "length": (
            length_levels,
            upright_top,
            run(upright_x),
            pair_ys,
            (-pair_max, 0.0),
            mating_level,
            "length",
        ),
        "outside_face": (
            depth_levels,
            mating_level,
            run(xr["outside"]),
            split_ys,
            (-height, 0.0),
            width,
            "outside",
        ),
        "face_off": (
            [-grip],
            0.0,
            run(xr["face_off"]),
            split_ys,
            (-height, 0.0),
            width,
            "face_off",
        ),
    }
    jobs = []
    for key, (levels, top, xs, ys, _y, _span, frame) in faces.items():
        if key == "face_off":
            continue
        jobs.append(
            {
                **em_tool,
                "frame": frame,
                "label": key.replace("_", " "),
                "stock": stocks[frame],
                "ops": [
                    [
                        key,
                        f"face the {key.replace('_', ' ')}",
                        _face(levels, top, xs, ys),
                    ]
                ],
            }
        )
    clear = pre_depth + CLEAR_MM
    jobs.append(
        {
            **spot_tool,
            "frame": "outside",
            "label": "ear spot",
            "stock": stocks["outside"],
            "ops": [
                [
                    "ear_spot",
                    "spot both tap drills",
                    [
                        line
                        for xy in holes
                        for line in _spot(xy, pre_depth, pre_depth - spot_depth, clear)
                    ],
                ]
            ],
        }
    )
    jobs.append(
        {
            **drill_tool,
            "frame": "outside",
            "label": "ear drill",
            "stock": stocks["outside"],
            "ops": [
                [
                    "ear_drill",
                    "drill both tap drills #29",
                    [
                        line
                        for xy in holes
                        for line in _pecked(xy, pre_depth, tip, peck, clear)
                    ],
                ]
            ],
        }
    )

    # The pair bore: a climbing helix down from the taller half's top at the
    # rough radius to the run past the underside, a flat turn there, out to
    # the finish radius (the flutes now span the whole wall), a finish turn
    # and a spring turn, back to the centre, up. The opening file goes down
    # the open bore's centre, out to the opened radius, two turns, back.
    bore_clear = _r(bore_top + CLEAR_MM)
    rough = [
        f"G0 Z{bore_clear:.3f}",
        f"G0 X{_r(bore_x + r_rough):.3f} Y0.000",
        f"G0 Z{_r(bore_top + SAFE_MM):.3f}",
        f"G1 Z{_r(bore_top):.3f} F{{feed}}",
    ]
    for k in range(turns):
        rough += _circle(
            bore_x, r_rough, bore_top - k * pitch, bore_top - (k + 1) * pitch
        )
    rough += _circle(bore_x, r_rough, bore_bottom, bore_bottom)
    rough.append(f"G1 X{_r(bore_x + r_finish):.3f} F{{feed}}")
    rough += _circle(bore_x, r_finish, bore_bottom, bore_bottom) * 2
    rough += [f"G1 X{bore_x:.3f} F{{feed}}", f"G0 Z{bore_clear:.3f}"]
    opening = [
        f"G0 Z{bore_clear:.3f}",
        f"G0 X{bore_x:.3f} Y0.000",
        f"G0 Z{_r(bore_top + SAFE_MM):.3f}",
        f"G1 Z{_r(bore_bottom):.3f} F{{feed}}",
        f"G1 X{_r(bore_x + r_open):.3f} F{{feed}}",
        *(_circle(bore_x, r_open, bore_bottom, bore_bottom) * 2),
        f"G1 X{bore_x:.3f} F{{feed}}",
        f"G0 Z{bore_clear:.3f}",
    ]
    for key, label, lines in (
        ("pair_bore", "interpolate the pair's bore", rough),
        ("bore_open", "open the bore", opening),
    ):
        jobs.append(
            {
                **bore_tool,
                "frame": "pair",
                "label": label,
                "stock": stocks["pair"],
                "ops": [[key, label, lines]],
            }
        )
    levels, top, xs, ys, _y, _span, frame = faces["face_off"]
    jobs.append(
        {
            **em_tool,
            "frame": frame,
            "label": "face off",
            "stock": stocks[frame],
            "ops": [
                [
                    "face_off",
                    "face the grip offset off the mating face",
                    _face(levels, top, xs, ys),
                ]
            ],
        }
    )

    # One file per hole to tap (as the magnifying clamp's): the tap guide
    # loaded by the file's own M6, Z to the machine's top before any XY, over
    # the hole, M30: the controller ends Idle for the operator's jog.
    manual = {}
    for k, xy in enumerate(holes, 1):
        what = f"TAP DRILL {k}, THE ONE {'NEAR' if k == 1 else 'FAR FROM'} N"
        manual[f"tap_{k}"] = {
            "tool": numbers["tap-guide"],
            "label": names["tap-guide"],
            "setting": f"SPINDLE STAYS OFF. NEXT: 8-32 TAP IN {what}",
            "gcode": [
                f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
                f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
                f"(8-32 TAP IN {what}. JOG Z DOWN TO PUSH THE GUIDE POINT HOME IN THE WRENCH."
                " TAP BY HAND THROUGH TO THE NOTED DRO Z, PUSHING THE POINT HOME EACH 1/2 IN,"
                " READ WITH THE POINT PUSHED HOME. JOG Z UP CLEAR)",
                "M30",
            ],
            "at": xy,
        }

    # Keep-outs.
    def jaws(
        z_top: float, x: tuple[float, float], y: tuple[float, float]
    ) -> list[dict[str, Any]]:
        mid = (x[0] + x[1]) / 2
        span = (mid - jaw_w / 2, mid + jaw_w / 2)
        return [
            _box("moving jaw", span, (y[0] - JAW_DEPTH_MM, y[0]), z_top),
            _box("fixed jaw", span, (y[1], y[1] + JAW_DEPTH_MM), z_top),
        ]

    def parallels(
        x: tuple[float, float], y: tuple[float, float]
    ) -> list[dict[str, Any]]:
        mid = (x[0] + x[1]) / 2
        span = (mid - PARALLEL_LENGTH_MM / 2, mid + PARALLEL_LENGTH_MM / 2)
        return [
            _box("moving-jaw parallels", span, (y[0], y[0] + t), 0.0),
            _box("fixed-jaw parallels", span, (y[1] - t, y[1]), 0.0),
        ]

    upright_base = -(blank_min - end_skim)
    length_mid = mating_level / 2
    length_jaw_span = (length_mid - jaw_w / 2, length_mid + jaw_w / 2)
    keep = {
        "bottom_face": jaws(skim_grip, raw_x, (-section, 0.0)),
        "mating_face": _jaws_with_rod(skim_grip, raw_x, bottom_level, jaw_w, rod_dia),
        "top_face": _jaws_with_rod(height_grip, raw_x, mating_level, jaw_w, rod_dia),
        "first_end": jaws(upright_grip + upright_base, upright_x, (-height, 0.0)),
        "length": [
            _box(
                "moving jaw",
                length_jaw_span,
                (-pair_max - JAW_DEPTH_MM, -pair_min),
                upright_grip,
            ),
            _box(
                "fixed jaw",
                length_jaw_span,
                (0.0, JAW_DEPTH_MM),
                upright_grip,
            ),
        ],
        "outside_face": jaws(lying_grip, xr["outside"], (-height, 0.0)),
        "face_off": jaws(lying_grip - pre_depth, xr["face_off"], (-height, 0.0)),
    }
    # Work stop rod: left end in Setups 2-8 and 11 (in face-off the
    # parallels' top is pre-face depth below Z0; the shallowest back brings
    # the rod nearest the cut); none in Setup 10.
    keep["bottom_face"].append(_stop_rod(p, 0.0, -1, (-section, 0.0)))
    keep["mating_face"].append(_stop_rod(p, 0.0, -1, (-bottom_level, 0.0)))
    keep["top_face"].append(_stop_rod(p, 0.0, -1, (-mating_level, 0.0)))
    keep["first_end"].append(_stop_rod(p, 0.0, -1, (-height, 0.0), upright_base))
    keep["length"].append(_stop_rod(p, 0.0, -1, (-pair_max, 0.0)))
    keep["outside_face"].append(_stop_rod(p, 0.0, -1, (-height, 0.0)))
    keep["face_off"].append(_stop_rod(p, 0.0, -1, (-height, 0.0), -pre_min))
    drill_keep = keep["outside_face"] + parallels(xr["outside"], (-height, 0.0))
    # The bolted pair's N ends stand pair_jaw_inset_mm in from the jaws' left
    # end, the pair right of the jaws' centre: the back's parallel, stopped
    # short of the bore, runs left past the jaws' end, and its middle must
    # stand over the vise bed or it tips off before the pair is on it. The
    # front's parallel is centred on the jaws (it is shorter than they are),
    # and the whole pair must stand over it.
    jaw_mid = jaw_w / 2 - p["pair_jaw_inset_mm"]
    back_parallel = (
        bore_x - p["back_parallel_end_mm"] - PARALLEL_LENGTH_MM,
        bore_x - p["back_parallel_end_mm"],
    )
    if (back_parallel[0] + back_parallel[1]) / 2 <= jaw_mid - jaw_w / 2:
        raise ValueError(
            "the back's parallel tips off the vise bed: its middle is past the jaws' end"
        )
    if not (
        jaw_mid - PARALLEL_LENGTH_MM / 2 <= 0.0
        and width <= jaw_mid + PARALLEL_LENGTH_MM / 2
    ):
        raise ValueError("the pair reaches past an end of the front's parallel")
    _agree(plan, "vise_pair_inset_mm", -p["pair_jaw_inset_mm"])
    pair_keep = [
        _box(
            "fixed jaw",
            (jaw_mid - jaw_w / 2, jaw_mid + jaw_w / 2),
            (pre_min, pre_min + JAW_DEPTH_MM),
            p["vise_jaw_height_mm"] - p["pair_parallel_height_mm"],
        ),
        _box(
            "1-2-3 block",
            (
                bore_x - p["spacer_block_width_mm"] / 2,
                bore_x + p["spacer_block_width_mm"] / 2,
            ),
            (-front_max - p["spacer_block_length_mm"], -front_min),
            p["spacer_block_height_mm"] - p["pair_parallel_height_mm"],
        ),
        _box(
            "front parallel",
            (jaw_mid - PARALLEL_LENGTH_MM / 2, jaw_mid + PARALLEL_LENGTH_MM / 2),
            (-front_max, -front_min + t),
            0.0,
        ),
        _box("back parallel", back_parallel, (pre_min - t, pre_max), 0.0),
    ]

    tn = numbers
    expect: list[list[Any]] = []

    def face_checks(key: str) -> list[list[Any]]:
        levels, top, _xs, _ys, y, span, _frame_key = faces[key]
        return [
            ["depth", {"z_min": _r(levels[-1])}],
            ["rapids_clear", {"z_top": top}],
            ["air_feed", {"z_top": top}],
            *[
                [
                    "face_passes",
                    {
                        "z": _r(z),
                        "y": list(y),
                        "max_engagement": step_max,
                        "radius": r,
                        "span": span,
                        "corner": corner,
                        "overhang": FACE_OVERHANG_MM,
                    },
                ]
                for z in levels
            ],
            ["keep_out", {"radius": r, "boxes": keep[key]}],
        ]

    def hole_checks(bottom: float, radius: float) -> list[list[Any]]:
        return [
            ["holes", {"centres": holes, "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": pre_depth, "open_holes": holes}],
            ["vertical_below_top", {"z_top": pre_depth}],
            ["air_feed", {"z_top": pre_depth}],
            ["keep_out", {"radius": radius, "boxes": drill_keep}],
        ]

    single = {
        "sh-column-clamp-01-bottom": "bottom_face",
        "sh-column-clamp-02-mating": "mating_face",
        "sh-column-clamp-03-height": "top_face",
        "sh-column-clamp-04-first-end": "first_end",
        "sh-column-clamp-05-length": "length",
        "sh-column-clamp-06-face": "outside_face",
        "sh-column-clamp-back-15-face-off": "face_off",
    }
    for name, key in single.items():
        top = faces[key][1]
        expect += [
            [
                name,
                "tool_changes",
                {"z_top": top, "tools": [tn["em-half"]], "loads_first": True},
            ],
            [name, "spindle", {"rpm": [[face_rpm]]}],
            [name, "pauses", {"z_top": top, "count": 0}],
            *[[name, check, kwargs] for check, kwargs in face_checks(key)],
        ]
    for name, tool, rpm, bottom, radius in (
        ("sh-column-clamp-back-07-spot", "spot", spot_rpm, pre_depth - spot_depth, CENTRE_DRILL["body_mm"] / 2),
        ("sh-column-clamp-back-08-drill", "drill-29", drill_rpm, tip, d29 / 2),
    ):
        expect += [
            [name, "tool_changes", {"z_top": pre_depth, "tools": [tn[tool]], "loads_first": True}],
            [name, "spindle", {"rpm": [[rpm]]}],
            [name, "pauses", {"z_top": pre_depth, "count": 0}],
            [name, "depth", {"z_min": _r(bottom)}],
            *[[name, check, kwargs] for check, kwargs in hole_checks(bottom, radius)],
        ]
    for name, key in (
        ("sh-column-clamp-back-09-tap-1", "tap_1"),
        ("sh-column-clamp-back-10-tap-2", "tap_2"),
    ):
        expect += [
            [
                name,
                "tap_stop",
                {
                    "tool": tn["tap-guide"],
                    "at": manual[key]["at"],
                    "machine_top": MACHINE_Z_TOP_MM,
                },
            ],
            [name, "air_feed", {"z_top": pre_depth}],
        ]
    window = [[bore_x - big - 1.0, bore_x + big + 1.0], [-big - 1.0, big + 1.0]]
    for name, radius in (
        ("sh-column-clamp-13-pair-bore", r_finish),
        ("sh-column-clamp-14-bore-open", r_open),
    ):
        expect += [
            [
                name,
                "tool_changes",
                {"z_top": bore_top, "tools": [tn["em-half"]], "loads_first": True},
            ],
            [name, "spindle", {"rpm": [[bore_rpm]]}],
            [name, "pauses", {"z_top": bore_top, "count": 0}],
            [name, "depth", {"z_min": _r(bore_bottom)}],
            [
                name,
                "bounds",
                {
                    "window": window,
                    "x": [_r(bore_x - radius), _r(bore_x + radius)],
                    "y": [-_r(radius), _r(radius)],
                    "z_min": _r(bore_bottom),
                    "arc": "G3",
                    "z_top": bore_top,
                },
            ],
            [name, "rapids_clear", {"z_top": bore_top}],
            [name, "air_feed", {"z_top": bore_top}],
            [name, "keep_out", {"radius": r, "boxes": pair_keep}],
            # The bore climbs (G3 inside it), as the module docstring says.
            [
                name,
                "arcs",
                {
                    "z_top": bore_top,
                    "centres": [(bore_x, 0.0)],
                    "part": "outside",
                    "cut": "climb",
                },
            ],
        ]

    return {
        "step": step_path,
        "frames": frames,
        "jobs": jobs,
        "manual": manual,
        "expect": expect,
    }


def _tool_numbers(plan: dict[str, Any], tools: tuple[str, ...]) -> dict[str, int]:
    """Each of ``tools``' T number: the ``number`` the plan gives it, one
    number to one tool over the whole plan."""
    numbered = {
        tool["id"]: tool["number"] for tool in plan["tools"] if "number" in tool
    }
    missing = sorted(set(tools) - set(numbered))
    if missing:
        raise ValueError(f"plan tools lack a number: {missing}")
    if len(set(numbered.values())) != len(numbered):
        raise ValueError(f"plan tool numbers are not one to a tool: {numbered}")
    return {tool: numbered[tool] for tool in tools}


def _shared(ctx: dict[str, Any]) -> dict[str, Any]:
    """What a half derives for the shared programs: each one's Job (but for
    the name of its model frame, the half's own) and its checks."""
    jobs = {
        job["ops"][0][0]: {key: value for key, value in job.items() if key != "frame"}
        for job in ctx["jobs"]
        if job["ops"][0][0] in SHARED.values()
    }
    checks = {
        name: [entry[1:] for entry in ctx["expect"] if entry[0] == name]
        for name in SHARED
    }
    return {name: [jobs[key], checks[name]] for name, key in SHARED.items()}


def context(
    features: dict[str, dict[str, Any]],
    plans: dict[str, dict[str, Any]],
    shop: dict[str, Any],
    steps: dict[str, str],
) -> dict[str, Any]:
    """Both halves' programs. ``features``, ``plans`` and ``steps`` are by
    half (``front``, ``back``); each plan is that half's reading of the
    family plan."""
    # #3255: each half's pair-setup other_half_depth_* must match its mate's
    # manifest depth band (the back's pre-face band includes grip_offset_nominal).
    front_depth = features["front"]["features"]["bar_face"]["depth"]
    _agree(plans["back"], "other_half_depth_min_mm", front_depth[0])
    _agree(plans["back"], "other_half_depth_max_mm", front_depth[1])
    back_grip = features["back"]["features"]["mating_face"]["grip_offset_nominal"]
    back_depth = features["back"]["features"]["back_face"]["depth"]
    _agree(plans["front"], "other_half_depth_min_mm", back_depth[0] + back_grip)
    _agree(plans["front"], "other_half_depth_max_mm", back_depth[1] + back_grip)

    halves = {
        "front": _front_context(
            features["front"], plans["front"], shop, steps["front"]
        ),
        "back": _back_context(features["back"], plans["back"], shop, steps["back"]),
    }
    # One CC set: both halves must ask for the same moves and the same checks.
    front, back = (_shared(ctx) for ctx in halves.values())
    for name in SHARED:
        if front[name] != back[name]:
            raise ValueError(
                f"{name}: the front and the back derive different programs; "
                "a shared program cuts every blank alike"
            )
    plan = plans["front"]
    frames: dict[str, Any] = {}
    jobs: list[dict[str, Any]] = []
    manual: dict[str, Any] = {}
    expect: list[list[Any]] = []
    for half, ctx in halves.items():
        frames |= {f"{half}.{key}": frame for key, frame in ctx["frames"].items()}
        for job in ctx["jobs"]:
            shared = job["ops"][0][0] in SHARED.values()
            if shared and half != "front":
                continue
            jobs.append(
                {
                    **job,
                    "frame": f"{half}.{job['frame']}",
                    "ops": [
                        [key if shared else f"{half}.{key}", label, lines]
                        for key, label, lines in job["ops"]
                    ],
                }
            )
        manual |= {f"{half}.{key}": section for key, section in ctx["manual"].items()}
        expect += [
            entry
            for entry in ctx["expect"]
            if half == "front" or entry[0].partition("@")[0] not in SHARED
        ]
    # Only the models a posted job cuts are imported: the back's copies of
    # the shared programs' frames have no job.
    frames = {key: frames[key] for key in dict.fromkeys(job["frame"] for job in jobs)}
    posted = {entry[0].partition("@")[0] for entry in expect}
    if posted != {name for name, _ops in PROGRAMS}:
        raise ValueError(f"expectations name {sorted(posted)}, not PROGRAMS")
    numbers = _tool_numbers(plan, tuple(dict.fromkeys(FRONT_TOOLS + BACK_TOOLS)))

    import _cam_fixtures

    # _stop_rod's keep_out box already adds stop_clear_min_mm above the rod's
    # physical top; shift it back to stop_rod_top_max_mm so check_fixtures
    # applies the shop's 1.0 mm floor against the real rod instead of double-counting.
    stop_shift = -float(plan["parameters"]["stop_clear_min_mm"])
    # Each program's parallels from the plan's setup that runs it (the
    # fixtures check reads one plan per half; riser_height_mm is shared).
    parallel_heights: dict[str, float] = {}
    for half_plan in plans.values():
        for setup in half_plan["setups"]:
            hold = setup.get("vise_hold")
            if isinstance(hold, dict) and "parallel_height_mm" in hold:
                for program in setup.get("programs", ()):
                    parallel_heights[program] = _resolve(
                        half_plan,
                        hold["parallel_height_mm"],
                        f"{program} vise_hold.parallel_height_mm",
                    )
    merged_plan = {
        "parameters": plan["parameters"],
        "tools": plan["tools"],
        "setups": [*plans["front"]["setups"], *plans["back"]["setups"]],
    }
    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=merged_plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides={
            name: {
                "z_shifts": {"work stop rod": stop_shift},
                **(
                    {"parallel_height": parallel_heights[name]}
                    if name in parallel_heights
                    else {}
                ),
            }
            for name, _ops in PROGRAMS
        },
    )
    return {
        "stem": STEM,
        "steps": steps,
        "comment": COMMENT,
        "frames": frames,
        "names": {tool["id"]: tool["name"] for tool in plan["tools"]},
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
    section, on its half's model; returns {"ops": {operation key: operation or
    manual section}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc,
            f"Clamp {key}",
            ctx["steps"][key.partition(".")[0]],
            frame["origin"],
            frame["axes"],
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
    """What the as-machined report needs: each half's sawn blank (sh-column-clamp-01-bottom's
    stock box, the fixed sawn end at X0, the sawn length along +X at the plan's
    band and its middle) and its route. A half runs the shared CC programs
    in its own frames, then its own; the bolted pair (sh-column-clamp-13-pair-bore) is posted in the
    back's ``pair`` frame, where the front sits at its own model coordinates
    (mating face on model X0, N ends and B faces flush, the bore on both
    axes), which both exports must show. sh-column-clamp-14-bore-open runs only when the gauge reads
    the bore small, so the route leaves it out."""
    halves = {
        "front": _front_context(
            inputs.features["front"],
            inputs.plan["front"],
            inputs.shop,
            inputs.steps["front"],
        ),
        "back": _back_context(
            inputs.features["back"],
            inputs.plan["back"],
            inputs.shop,
            inputs.steps["back"],
        ),
    }
    front, back = (inputs.features[h]["features"] for h in ("front", "back"))
    same = (
        math.isclose(
            front["near_side"]["plane"]["value"],
            back["near_side"]["plane"]["value"],
            abs_tol=1e-6,
        )
        and math.isclose(
            front["bottom_face"]["plane"]["value"],
            back["bottom_face"]["plane"]["value"],
            abs_tol=1e-6,
        )
        and front["mating_face"]["plane"]["value"] == 0.0
        and front["bore"]["at"] == back["bore"]["at"]
    )
    if not same:
        raise ValueError("the front is not at the back's model coordinates in the pair")
    p = inputs.plan["front"]["parameters"]
    lengths = {
        "nominal": (p["blank_length_min_in"] + p["blank_length_max_in"]) / 2 * IN,
        "min": p["blank_length_min_in"] * IN,
        "max": p["blank_length_max_in"] * IN,
    }
    parts = {}
    for half, own in halves.items():
        frame_of = {op[0]: job["frame"] for job in own["jobs"] for op in job["ops"]}
        route = []
        for name, keys in PROGRAMS:
            if name == "sh-column-clamp-14-bore-open":
                continue
            flat = [
                key
                for item in keys
                for key in ((item,) if isinstance(item, str) else item)
            ]
            if name in SHARED:
                route.append([name, f"{half}.{frame_of[SHARED[name]]}"])
            elif name == "sh-column-clamp-13-pair-bore":
                route.append([name, "back.pair"])
            elif all(key.startswith(f"{half}.") for key in flat):
                found = {
                    frame_of[key.partition(".")[2]]
                    for key in flat
                    if key.partition(".")[2] in frame_of
                }
                route.append([name, f"{half}.{found.pop()}" if found else None])
        stock = next(
            job["stock"] for job in own["jobs"] if job["ops"][0][0] == "bottom_face"
        )
        parts[half] = {
            "blank": {
                "frame": f"{half}.bottom",
                "box": [[0.0, lengths["nominal"]], stock[1], stock[2]],
                "length": {"axis": "x", "keep": "min", "mm": lengths},
            },
            "route": route,
        }
    return {
        "parts": parts,
        "frames": {
            f"{h}.{key}": f for h, own in halves.items() for key, f in own["frames"].items()
        },
        "skip": {
            "sh-column-clamp-14-bore-open": "runs only when the gauge reads the bore small"
        },
    }
